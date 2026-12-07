import Sparkle

/// Sparkle 自动更新：检查、下载、替换安装并重启。
/// 更新源和公钥在 Config/Info.plist；"自动检查新版本"开关跟设置里的偏好同步。
@MainActor
final class AppUpdater {
    static let shared = AppUpdater()

    private let controller = SPUStandardUpdaterController(startingUpdater: false, updaterDelegate: nil, userDriverDelegate: nil)

    func start(automaticChecks: Bool) {
        setAutomaticChecks(automaticChecks)
        controller.startUpdater()
    }

    func setAutomaticChecks(_ on: Bool) {
        #if DEBUG
        // 调试构建不自动检查，免得开发时总弹更新窗口；手动检查仍可用
        controller.updater.automaticallyChecksForUpdates = false
        #else
        controller.updater.automaticallyChecksForUpdates = on
        #endif
    }

    /// 手动检查：有新版本时弹出 Sparkle 的更新窗口，已是最新也会告诉用户。
    func checkForUpdates() {
        controller.checkForUpdates(nil)
    }
}
