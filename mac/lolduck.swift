// lolduck：macOS 14.2+ 的小工具，用 Core Audio 进程 Tap 单独调节某些程序的音量。
//
//   lolduck tap <pid>...      静音这些进程，并按 stdin 里给的倍率重新播放它们的声音
//                             stdin 每行一个命令：  g 0.35   （设置倍率）   q   （退出）
//                             退出（或被杀掉）后系统会立即恢复这些进程的原声。
//                             返回码 2 = 这些进程目前没有音频（还没出过声），可稍后重试。
//                             stdout 每 25 毫秒输出一行 “l 0.52”：被接管声音的原始峰值，用于节拍分析。
//   lolduck running <pid>...  打印 1 / 0：这些进程当前是否正在输出声音
//   lolduck playpause         发送一次“播放/暂停”媒体键
//
// 编译： swiftc -O lolduck.swift -o lolduck

import AppKit
import AudioToolbox
import CoreAudio
import Foundation

func fail(_ msg: String, _ code: Int32 = 1) -> Never {
    FileHandle.standardError.write((msg + "\n").data(using: .utf8)!)
    exit(code)
}

func addr(_ sel: AudioObjectPropertySelector) -> AudioObjectPropertyAddress {
    AudioObjectPropertyAddress(mSelector: sel,
                               mScope: kAudioObjectPropertyScopeGlobal,
                               mElement: kAudioObjectPropertyElementMain)
}

func processObject(for pid: pid_t) -> AudioObjectID? {
    var a = addr(kAudioHardwarePropertyTranslatePIDToProcessObject)
    var p = pid
    var obj = AudioObjectID(kAudioObjectUnknown)
    var size = UInt32(MemoryLayout<AudioObjectID>.size)
    let err = AudioObjectGetPropertyData(AudioObjectID(kAudioObjectSystemObject), &a,
                                         UInt32(MemoryLayout<pid_t>.size), &p, &size, &obj)
    if err != noErr || obj == AudioObjectID(kAudioObjectUnknown) { return nil }
    return obj
}

func isRunningOutput(_ obj: AudioObjectID) -> Bool {
    var a = addr(kAudioProcessPropertyIsRunningOutput)
    var v: UInt32 = 0
    var size = UInt32(MemoryLayout<UInt32>.size)
    return AudioObjectGetPropertyData(obj, &a, 0, nil, &size, &v) == noErr && v != 0
}

func defaultOutputUID() -> String? {
    var a = addr(kAudioHardwarePropertyDefaultOutputDevice)
    var dev = AudioDeviceID(0)
    var size = UInt32(MemoryLayout<AudioDeviceID>.size)
    guard AudioObjectGetPropertyData(AudioObjectID(kAudioObjectSystemObject), &a, 0, nil, &size, &dev) == noErr else {
        return nil
    }
    var ua = addr(kAudioDevicePropertyDeviceUID)
    var uid: CFString = "" as CFString
    size = UInt32(MemoryLayout<CFString>.size)
    let err = withUnsafeMutablePointer(to: &uid) { AudioObjectGetPropertyData(dev, &ua, 0, nil, &size, $0) }
    return err == noErr ? (uid as String) : nil
}

func pids(_ args: ArraySlice<String>) -> [pid_t] { args.compactMap { pid_t($0) } }

// ---------------- 媒体键 ----------------
func postPlayPause() {
    let NX_KEYTYPE_PLAY: Int = 16
    for down in [true, false] {
        let flags = NSEvent.ModifierFlags(rawValue: down ? 0xa00 : 0xb00)
        let data1 = (NX_KEYTYPE_PLAY << 16) | ((down ? 0xa : 0xb) << 8)
        let ev = NSEvent.otherEvent(with: .systemDefined, location: .zero, modifierFlags: flags,
                                    timestamp: 0, windowNumber: 0, context: nil,
                                    subtype: 8, data1: data1, data2: -1)
        ev?.cgEvent?.post(tap: .cghidEventTap)
    }
}

// ---------------- Tap ----------------
final class Gain: @unchecked Sendable {
    var target: Float = 1
    var current: Float = 1
    var peak: Float = 0
}

func runTap(_ pidList: [pid_t]) -> Never {
    let objs = pidList.compactMap(processObject(for:))
    if objs.isEmpty { fail("no audio process for given pids", 2) }
    guard let outUID = defaultOutputUID() else { fail("no default output device") }

    let desc = CATapDescription(stereoMixdownOfProcesses: objs)
    desc.uuid = UUID()
    desc.muteBehavior = .mutedWhenTapped
    desc.isPrivate = true
    desc.name = "LOLMusic duck"

    var tapID = AudioObjectID(kAudioObjectUnknown)
    var err = AudioHardwareCreateProcessTap(desc, &tapID)
    if err != noErr { fail("AudioHardwareCreateProcessTap failed: \(err)（可能没有系统录音权限）") }

    let aggDesc: [String: Any] = [
        kAudioAggregateDeviceNameKey: "LOLMusic duck",
        kAudioAggregateDeviceUIDKey: UUID().uuidString,
        kAudioAggregateDeviceMainSubDeviceKey: outUID,
        kAudioAggregateDeviceIsPrivateKey: true,
        kAudioAggregateDeviceIsStackedKey: false,
        kAudioAggregateDeviceTapAutoStartKey: true,
        kAudioAggregateDeviceSubDeviceListKey: [[kAudioSubDeviceUIDKey: outUID]],
        kAudioAggregateDeviceTapListKey: [[kAudioSubTapDriftCompensationKey: true,
                                          kAudioSubTapUIDKey: desc.uuid.uuidString]],
    ]
    var aggID = AudioObjectID(kAudioObjectUnknown)
    err = AudioHardwareCreateAggregateDevice(aggDesc as CFDictionary, &aggID)
    if err != noErr {
        AudioHardwareDestroyProcessTap(tapID)
        fail("AudioHardwareCreateAggregateDevice failed: \(err)")
    }

    let gain = Gain()
    var procID: AudioDeviceIOProcID?
    let queue = DispatchQueue(label: "lolduck.io", qos: .userInteractive)
    err = AudioDeviceCreateIOProcIDWithBlock(&procID, aggID, queue) { _, inData, _, outData, _ in
        let ins = UnsafeMutableAudioBufferListPointer(UnsafeMutablePointer(mutating: inData))
        let outs = UnsafeMutableAudioBufferListPointer(outData)
        for o in outs { if let d = o.mData { memset(d, 0, Int(o.mDataByteSize)) } }
        // Tap 的数据在输入缓冲区最后一个（前面可能是输出设备自带的输入流）
        guard ins.count > 0, outs.count > 0,
              let src = ins[ins.count - 1].mData?.assumingMemoryBound(to: Float.self),
              let dst = outs[0].mData?.assumingMemoryBound(to: Float.self) else { return }
        let inCh = max(Int(ins[ins.count - 1].mNumberChannels), 1)
        let outCh = max(Int(outs[0].mNumberChannels), 1)
        let frames = min(Int(ins[ins.count - 1].mDataByteSize) / (4 * inCh),
                         Int(outs[0].mDataByteSize) / (4 * outCh))
        let start = gain.current
        let end = gain.target
        let step = frames > 0 ? (end - start) / Float(frames) : 0
        var g = start
        var pk: Float = 0
        for f in 0..<frames {
            g += step
            for c in 0..<outCh {
                let v = src[f * inCh + min(c, inCh - 1)]
                pk = max(pk, abs(v))
                dst[f * outCh + c] = v * g
            }
        }
        gain.current = end
        if pk > gain.peak { gain.peak = pk }
    }
    if err != noErr {
        AudioHardwareDestroyAggregateDevice(aggID)
        AudioHardwareDestroyProcessTap(tapID)
        fail("AudioDeviceCreateIOProcIDWithBlock failed: \(err)")
    }

    func cleanup() {
        AudioDeviceStop(aggID, procID)
        if let p = procID { AudioDeviceDestroyIOProcID(aggID, p) }
        AudioHardwareDestroyAggregateDevice(aggID)
        AudioHardwareDestroyProcessTap(tapID)
    }

    err = AudioDeviceStart(aggID, procID)
    if err != noErr { cleanup(); fail("AudioDeviceStart failed: \(err)") }
    print("ready")
    fflush(stdout)

    let levelQueue = DispatchQueue(label: "lolduck.level")
    let timer = DispatchSource.makeTimerSource(queue: levelQueue)
    timer.schedule(deadline: .now(), repeating: .milliseconds(25))
    timer.setEventHandler {
        let p = gain.peak
        gain.peak = 0
        print(String(format: "l %.4f", p))
        fflush(stdout)
    }
    timer.resume()

    while let line = readLine() {
        let parts = line.split(separator: " ")
        if parts.first == "q" { break }
        if parts.first == "g", parts.count > 1, let v = Float(parts[1]) {
            gain.target = max(0, min(1, v))
        }
    }
    timer.cancel()
    cleanup()
    exit(0)
}

// ---------------- main ----------------
let args = CommandLine.arguments
guard args.count >= 2 else { fail("usage: lolduck tap|running|playpause [pid...]") }
switch args[1] {
case "tap":
    runTap(pids(args.dropFirst(2)))
case "running":
    let running = pids(args.dropFirst(2)).compactMap(processObject(for:)).contains(where: isRunningOutput)
    print(running ? "1" : "0")
case "playpause":
    postPlayPause()
default:
    fail("unknown command \(args[1])")
}
