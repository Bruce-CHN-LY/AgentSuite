import AppKit
let folder=URL(fileURLWithPath:"Agent.iconset")
try FileManager.default.createDirectory(at:folder,withIntermediateDirectories:true)
for size in [16,32,128,256,512] {
  for ratio in [1,2]{
    let n=size*ratio
    let rep=NSBitmapImageRep(bitmapDataPlanes:nil,pixelsWide:n,pixelsHigh:n,bitsPerSample:8,samplesPerPixel:4,hasAlpha:true,isPlanar:false,colorSpaceName:.deviceRGB,bytesPerRow:0,bitsPerPixel:0)!
    let g=NSGraphicsContext(bitmapImageRep:rep)!
    NSGraphicsContext.saveGraphicsState();NSGraphicsContext.current=g
    g.cgContext.scaleBy(x:CGFloat(n)/1024,y:CGFloat(n)/1024)
    let r=NSBezierPath(roundedRect:NSRect(x:92,y:92,width:840,height:840),xRadius:190,yRadius:190)
    NSGradient(starting:NSColor(red:0.04,green:0.15,blue:0.2,alpha:1),ending:NSColor(red:0.03,green:0.37,blue:0.38,alpha:1))!.draw(in:r,angle:75)
    for i in 0...2 {
      let y=CGFloat(375+142*i)
      let p=NSBezierPath();p.move(to:NSPoint(x:255,y:y))
      p.line(to:NSPoint(x:512,y:y-132));p.line(to:NSPoint(x:769,y:y))
      if i==2 {p.line(to:NSPoint(x:512,y:y+132));p.close()}
      p.lineJoinStyle = .round;p.lineCapStyle = .round;p.lineWidth = 52
      [NSColor(red:0.10,green:0.7,blue:0.62,alpha:1),NSColor(red:0.43,green:0.93,blue:0.84,alpha:1),NSColor.white][i].setStroke();p.stroke()
    }
    NSColor(red:1,green:0.76,blue:0.34,alpha:1).setFill()
    NSBezierPath(ovalIn:NSRect(x:464,y:611,width:96,height:96)).fill()
    g.flushGraphics();NSGraphicsContext.restoreGraphicsState()
    try rep.representation(using:.png,properties:[:])!.write(to:folder.appendingPathComponent("icon_\(size)x\(size)"+(ratio==1 ? "":"@2x")+".png"))
  }
}
