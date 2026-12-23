import Foundation
import CryptoKit
import CommonCrypto
import Security
import Darwin

func verify(_ ok:Bool) throws { if !ok {throw CocoaError(.fileReadCorruptFile)} }
func transform() throws {
    umask(0o077)
    let args=CommandLine.arguments
    try verify(args.count == 4)
    let pass=FileHandle.standardInput.readDataToEndOfFile()
    try verify((12...4096).contains(pass.count))
    let source=URL(fileURLWithPath:args[2])
    let size=try source.resourceValues(forKeys:[.fileSizeKey]).fileSize ?? 0
    try verify(size > 0 && size <= 512*1024*1024+64)
    let input=try Data(contentsOf:source)
    let magic=Data("AGENTSUITE15GCM1".utf8)
    let encrypt=args[1]=="seal"
    var salt=Data(count:16)
    if encrypt {
        let status=salt.withUnsafeMutableBytes{ SecRandomCopyBytes(kSecRandomDefault,16,$0.baseAddress!) }
        try verify(status == errSecSuccess)
    } else {
        try verify(args[1]=="open" && input.count>60 && input.starts(with:magic))
        salt=input.subdata(in:16..<32)
    }
    var key=Data(count:32)
    let status=key.withUnsafeMutableBytes { k in
        pass.withUnsafeBytes { p in salt.withUnsafeBytes { s in
            CCKeyDerivationPBKDF(CCPBKDFAlgorithm(kCCPBKDF2),p.bindMemory(to:Int8.self).baseAddress,pass.count,s.bindMemory(to:UInt8.self).baseAddress,16,CCPseudoRandomAlgorithm(kCCPRFHmacAlgSHA256),600000,k.bindMemory(to:UInt8.self).baseAddress,32)
        }}
    }
    try verify(status==kCCSuccess)
    let sym=SymmetricKey(data:key), head=magic+salt
    let out:Data
    if encrypt {
        let box=try AES.GCM.seal(input,using:sym,authenticating:head)
        out=head+box.combined!
    } else {
        let box=try AES.GCM.SealedBox(combined:input.dropFirst(32))
        out=try AES.GCM.open(box,using:sym,authenticating:head)
    }
    try out.write(to:URL(fileURLWithPath:args[3]),options:[.withoutOverwriting])
}
do {try transform()} catch {exit(1)}
