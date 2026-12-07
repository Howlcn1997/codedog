#!/bin/bash
# 构建可发布的 CodeDog：通用二进制（arm64 + x86_64）、ad-hoc 签名，产出 dmg / zip / SHA256SUMS。
# 用法：scripts/release.sh            产物在 release/
set -euo pipefail
cd "$(dirname "$0")/.."

VERSION=$(sed -nE 's/^ *MARKETING_VERSION: *"?([0-9][^"]*)"?.*/\1/p' project.yml | head -1)
[[ -n "$VERSION" ]] || { echo "无法从 project.yml 读取 MARKETING_VERSION" >&2; exit 1; }
echo "==> CodeDog $VERSION"

command -v xcodegen >/dev/null || { echo "需要 xcodegen：brew install xcodegen" >&2; exit 1; }
xcodegen generate --quiet

DERIVED=build/Release
rm -rf "$DERIVED" release
mkdir -p build
LOG=build/xcodebuild-release.log
# 不用 -quiet：新版 xcodebuild 在 -quiet 下会把成功的编译任务误报为 "exit code 0" 错误
if ! xcodebuild -project codedog.xcodeproj -scheme codedog -configuration Release \
  -destination 'generic/platform=macOS' -derivedDataPath "$DERIVED" \
  ARCHS="arm64 x86_64" ONLY_ACTIVE_ARCH=NO \
  CODE_SIGN_IDENTITY=- CODE_SIGN_STYLE=Manual \
  build > "$LOG" 2>&1; then
  grep -E "error:" "$LOG" | head -20 >&2 || true
  tail -20 "$LOG" >&2
  echo "构建失败，完整日志：$LOG" >&2
  exit 1
fi
grep -E "^\*\* BUILD" "$LOG"

APP="$DERIVED/Build/Products/Release/CodeDog.app"
[[ -d "$APP" ]] || { echo "构建失败：找不到 $APP" >&2; exit 1; }

echo "==> 校验"
for bin in "$APP/Contents/MacOS/CodeDog" "$APP/Contents/MacOS/codedog-cli"; do
  archs=$(lipo -archs "$bin")
  [[ "$archs" == *arm64* && "$archs" == *x86_64* ]] || { echo "$bin 不是通用二进制：$archs" >&2; exit 1; }
done
codesign --verify --deep --strict "$APP"
plist_version=$(/usr/libexec/PlistBuddy -c "Print CFBundleShortVersionString" "$APP/Contents/Info.plist")
[[ "$plist_version" == "$VERSION" ]] || { echo "版本不一致：Info.plist=$plist_version project.yml=$VERSION" >&2; exit 1; }
"$APP/Contents/MacOS/codedog-cli" --version | grep -qx "$VERSION"

echo "==> 打包"
mkdir -p release
NAME="CodeDog-$VERSION-mac-universal"
ditto -c -k --keepParent "$APP" "release/$NAME.zip"

# dmg 安装窗口（背景图、图标位置、隐藏工具栏）用 dmgbuild 直接写 .DS_Store，不依赖 Finder，CI 上也稳定
DMGENV=build/dmgenv
if [[ ! -x "$DMGENV/bin/dmgbuild" ]]; then
  python3 -m venv "$DMGENV"
  "$DMGENV/bin/pip" install --quiet --disable-pip-version-check dmgbuild==1.6.1
fi
"$DMGENV/bin/dmgbuild" -s scripts/dmg/settings.py -D app="$APP" -D background=scripts/dmg/background.tiff \
  "CodeDog $VERSION" "release/$NAME.dmg" 2>&1 | grep -v "deprecated" || true
[[ -f "release/$NAME.dmg" ]] || { echo "dmg 打包失败" >&2; exit 1; }

(cd release && shasum -a 256 *.dmg *.zip > SHA256SUMS.txt)

# Sparkle 更新源：只含这一版，随 Release 上传；App 读 releases/latest/download/appcast.xml。
# 私钥优先用环境变量 SPARKLE_PRIVATE_KEY（CI），否则用本机钥匙串里的。
echo "==> appcast"
REPO=Howlcn1997/codedog
SPARKLE_BIN="$DERIVED/SourcePackages/artifacts/sparkle/Sparkle/bin"
UPDATES=build/updates
rm -rf "$UPDATES" && mkdir -p "$UPDATES"
cp "release/$NAME.zip" "$UPDATES/"
KEY_ARGS=()
[[ -n "${SPARKLE_PRIVATE_KEY:-}" ]] && KEY_ARGS=(--ed-key-file -)
printf '%s' "${SPARKLE_PRIVATE_KEY:-}" | "$SPARKLE_BIN/generate_appcast" ${KEY_ARGS[@]+"${KEY_ARGS[@]}"} \
  --maximum-deltas 0 \
  --download-url-prefix "https://github.com/$REPO/releases/download/v$VERSION/" \
  --full-release-notes-url "https://github.com/$REPO/releases/tag/v$VERSION" \
  --link "https://github.com/$REPO" \
  -o release/appcast.xml "$UPDATES"
feed_version=$(xmllint --xpath 'string(/rss/channel/item/*[local-name()="shortVersionString"])' release/appcast.xml)
[[ "$feed_version" == "$VERSION" ]] || { echo "appcast.xml 里的版本是 $feed_version，应为 $VERSION" >&2; exit 1; }
signature=$(xmllint --xpath 'string(/rss/channel/item/enclosure/@*[local-name()="edSignature"])' release/appcast.xml)
[[ -n "$signature" ]] || { echo "appcast.xml 没有 EdDSA 签名" >&2; exit 1; }
printf '%s' "${SPARKLE_PRIVATE_KEY:-}" | "$SPARKLE_BIN/sign_update" ${KEY_ARGS[@]+"${KEY_ARGS[@]}"} --verify "release/$NAME.zip" "$signature" \
  || { echo "更新包签名校验失败" >&2; exit 1; }
# 本机用钥匙串签名时，确认钥匙串里的密钥就是 App 内置公钥对应的那把，否则用户装不上更新
if [[ -z "${SPARKLE_PRIVATE_KEY:-}" ]]; then
  public_key=$(/usr/libexec/PlistBuddy -c "Print SUPublicEDKey" "$APP/Contents/Info.plist")
  [[ "$("$SPARKLE_BIN/generate_keys" -p 2>/dev/null | tail -1)" == "$public_key" ]] \
    || { echo "钥匙串里的 Sparkle 密钥和 SUPublicEDKey 不一致" >&2; exit 1; }
fi
ls -lh release
echo "==> 完成：release/$NAME.{dmg,zip}"
