// noise_mac.swift - play steady white noise into an audio output's channels on macOS.
//   swiftc -O tools/mac/noise_mac.swift -o build/noise_mac
//   ./build/noise_mac "HX Stomp" 8 5,6 -40
// Picks the first output device whose name contains the first argument and plays, for SECONDS,
// white noise (xorshift32, fixed seed, uniform, so the same signal every run) at RMS LEVEL dBFS
// (default -40) on the listed channels (1-based); every other channel is silent. For transfer
// function measurements with tools/hx_freqresp.py: a low level keeps drive blocks in their linear range.
//   ./build/noise_mac --file OUT.f32 SECONDS [LEVEL]
// writes the same samples at 48 kHz to a file (raw float32) and plays nothing.
import CoreAudio
import Foundation

let args = CommandLine.arguments
let toFile = args.count > 1 && args[1] == "--file"
guard args.count >= 4, let seconds = Double(args[toFile ? 3 : 2]) else {
    FileHandle.standardError.write("usage: noise_mac DEVICE-NAME SECONDS CH[,CH..] [LEVEL_DBFS]\n".data(using: .utf8)!)
    exit(2)
}
let want = args[1]
let chans = args[3].split(separator: ",").compactMap { Int($0) }.map { $0 - 1 }
guard let levelDb = args.count > 4 ? Double(args[4]) : -40, levelDb <= -4.78 else {      // its peak is RMS + 4.77 dB
    FileHandle.standardError.write("LEVEL is a number up to -4.78 dBFS, not \(args[4])\n".data(using: .utf8)!)
    exit(2)
}
let amp = Float(pow(10.0, levelDb / 20.0) * 3.0.squareRoot())   // uniform in [-a, a] has RMS a / sqrt(3)
var state: UInt32 = 0x9e3779b9
func next() -> Float {
    state ^= state << 13; state ^= state >> 17; state ^= state << 5
    return (Float(state) / Float(UInt32.max) * 2 - 1) * amp
}
if toFile {
    let x = (0..<Int(seconds * 48000)).map { _ in next() }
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
var proc: AudioDeviceIOProcID?
let made = AudioDeviceCreateIOProcIDWithBlock(&proc, dev, nil) { _, _, _, outData, _ in
    let bufs = UnsafeMutableAudioBufferListPointer(outData)
    guard let b0 = bufs.first, b0.mNumberChannels > 0 else { return }
    let frames = Int(b0.mDataByteSize) / 4 / Int(b0.mNumberChannels)
    for f in 0..<frames {
        let v = next()
        var c = 0
        for b in bufs {
            let n = Int(b.mNumberChannels), p = b.mData!.assumingMemoryBound(to: Float.self)
            for k in 0..<n { p[f * n + k] = on[c + k] ? v : 0 }
            c += n
        }
    }
}
guard made == noErr, AudioDeviceStart(dev, proc) == noErr else { say("could not start the device"); exit(1) }
say("playing white noise (\(levelDb) dBFS RMS) on channel(s) \(chans.map { $0 + 1 }) of \(nch) at \(Int(rate)) Hz for \(seconds) s")
Thread.sleep(forTimeInterval: seconds)
AudioDeviceStop(dev, proc)
