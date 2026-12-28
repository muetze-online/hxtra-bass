// play_mac.swift - play a fixed test signal into an audio output's channels on macOS (no ffmpeg).
//   swiftc -O tools/mac/play_mac.swift -o build/play_mac
//   ./build/play_mac "HX Stomp" 6 5,6 [LEVEL]
// Picks the first output device whose name contains the first argument and plays, for SECONDS,
// a "pluck" every 0.5 s on the listed channels (1-based): a 110 Hz sawtooth with a 0.25 s decay,
// peak LEVEL (default 0.3). Every other channel is silent. With the HX Stomp's input block set to
// USB 5/6 this reamps the unit with the same signal every time (hx_smoke, record_mac).
//   ./build/play_mac --file OUT.f32 SECONDS [LEVEL]
// writes the same samples at 48 kHz to a file (raw float32) and plays nothing.
import CoreAudio
import Foundation

let args = CommandLine.arguments
let toFile = args.count > 1 && args[1] == "--file"
guard args.count >= 4, let seconds = Double(args[toFile ? 3 : 2]) else {
    FileHandle.standardError.write("usage: play_mac DEVICE-NAME SECONDS CH[,CH..] [LEVEL]\n".data(using: .utf8)!)
    exit(2)
}
let want = args[1]
let chans = args[3].split(separator: ",").compactMap { Int($0) }.map { $0 - 1 }
guard let level = args.count > 4 ? Float(args[4]) : 0.3, level >= 0, level <= 1 else {
    FileHandle.standardError.write("LEVEL is a peak from 0 to 1, not \(args[4])\n".data(using: .utf8)!)
    exit(2)
}
func pluck(_ t: Int, _ rate: Double) -> Float {
    let k = t % Int(rate * 0.5)
    let ph = (Double(k) * 110.0 / rate).truncatingRemainder(dividingBy: 1.0)
    return Float((2 * ph - 1) * exp(-Double(k) / (rate * 0.25))) * level
}
if toFile {
    let x = (0..<Int(seconds * 48000)).map { pluck($0, 48000) }
    try x.withUnsafeBufferPointer { Data(buffer: $0) }.write(to: URL(fileURLWithPath: args[2]))
    exit(0)
}
func say(_ s: String) { FileHandle.standardError.write((s + "\n").data(using: .utf8)!) }

func outputDevice(named want: String) -> AudioDeviceID? {
    var addr = AudioObjectPropertyAddress(mSelector: kAudioHardwarePropertyDevices,
                                          mScope: kAudioObjectPropertyScopeGlobal,
                                          mElement: kAudioObjectPropertyElementMain)
    var size: UInt32 = 0
    AudioObjectGetPropertyDataSize(AudioObjectID(kAudioObjectSystemObject), &addr, 0, nil, &size)
    var ids = [AudioDeviceID](repeating: 0, count: Int(size) / MemoryLayout<AudioDeviceID>.size)
    AudioObjectGetPropertyData(AudioObjectID(kAudioObjectSystemObject), &addr, 0, nil, &size, &ids)
    for id in ids {
        var nameAddr = AudioObjectPropertyAddress(mSelector: kAudioObjectPropertyName,
                                                  mScope: kAudioObjectPropertyScopeGlobal,
                                                  mElement: kAudioObjectPropertyElementMain)
        var name: Unmanaged<CFString>?
        var nsize = UInt32(MemoryLayout<Unmanaged<CFString>?>.size)
        AudioObjectGetPropertyData(id, &nameAddr, 0, nil, &nsize, &name)
        var outAddr = AudioObjectPropertyAddress(mSelector: kAudioDevicePropertyStreamConfiguration,
                                                 mScope: kAudioDevicePropertyScopeOutput,
                                                 mElement: kAudioObjectPropertyElementMain)
        var osize: UInt32 = 0
        AudioObjectGetPropertyDataSize(id, &outAddr, 0, nil, &osize)
        if let n = name?.takeRetainedValue() as String?, n.contains(want), osize > UInt32(MemoryLayout<AudioBufferList>.size) - 16 {
            return id
        }
    }
    return nil
}

guard let dev = outputDevice(named: want) else { say("no audio output like '\(want)'"); exit(1) }
// Plays straight through the device's own IOProc. AVAudioEngine stops for good when any other
// audio device comes or goes (a second unit rebooting), so it cannot be used next to one.
var rate = Float64(0), rateSize = UInt32(8)
var rateAddr = AudioObjectPropertyAddress(mSelector: kAudioDevicePropertyNominalSampleRate,
                                          mScope: kAudioObjectPropertyScopeGlobal, mElement: kAudioObjectPropertyElementMain)
AudioObjectGetPropertyData(dev, &rateAddr, 0, nil, &rateSize, &rate)
var cfgAddr = AudioObjectPropertyAddress(mSelector: kAudioDevicePropertyStreamConfiguration,
                                         mScope: kAudioDevicePropertyScopeOutput, mElement: kAudioObjectPropertyElementMain)
var cfgSize: UInt32 = 0
AudioObjectGetPropertyDataSize(dev, &cfgAddr, 0, nil, &cfgSize)
let cfg = UnsafeMutableRawPointer.allocate(byteCount: Int(cfgSize), alignment: 16)
AudioObjectGetPropertyData(dev, &cfgAddr, 0, nil, &cfgSize, cfg)
let nch = UnsafeMutableAudioBufferListPointer(cfg.assumingMemoryBound(to: AudioBufferList.self)).reduce(0) { $0 + Int($1.mNumberChannels) }
guard chans.count == args[3].split(separator: ",").count, chans.allSatisfy({ $0 >= 0 && $0 < nch }) else { say("channels \(args[3]): the device has \(nch) output channels"); exit(1) }
let on = (0..<nch).map { chans.contains($0) }
var t: Int = 0
var proc: AudioDeviceIOProcID?
let made = AudioDeviceCreateIOProcIDWithBlock(&proc, dev, nil) { _, _, _, outData, _ in
    let bufs = UnsafeMutableAudioBufferListPointer(outData)
    guard let b0 = bufs.first, b0.mNumberChannels > 0 else { return }
    let frames = Int(b0.mDataByteSize) / 4 / Int(b0.mNumberChannels)
    for f in 0..<frames {
        let v = pluck(t, rate)
        var c = 0
        for b in bufs {
            let m = Int(b.mNumberChannels), p = b.mData!.assumingMemoryBound(to: Float.self)
            for k in 0..<m { p[f * m + k] = on[c + k] ? v : 0 }
            c += m
        }
        t += 1
    }
}
guard made == noErr, AudioDeviceStart(dev, proc) == noErr else { say("could not start the device"); exit(1) }
say("playing plucks (110 Hz, peak \(level)) on channel(s) \(chans.map { $0 + 1 }) of \(nch) at \(Int(rate)) Hz for \(seconds) s")
Thread.sleep(forTimeInterval: seconds)
AudioDeviceStop(dev, proc)
