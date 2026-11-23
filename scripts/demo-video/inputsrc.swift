import Carbon
// 用法：inputsrc            打印当前输入法 id
//      inputsrc <id>       切换到指定输入法
let args = CommandLine.arguments
if args.count < 2 {
    let cur = TISCopyCurrentKeyboardInputSource().takeRetainedValue()
    print(Unmanaged<CFString>.fromOpaque(TISGetInputSourceProperty(cur, kTISPropertyInputSourceID)).takeUnretainedValue())
} else {
    let filter = [kTISPropertyInputSourceID: args[1]] as CFDictionary
    guard let list = TISCreateInputSourceList(filter, false)?.takeRetainedValue() as? [TISInputSource], let src = list.first else { print("not found"); exit(1) }
    print(TISSelectInputSource(src) == noErr ? "ok" : "fail")
}
