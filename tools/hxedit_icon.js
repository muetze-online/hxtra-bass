// hxedit_icon.js - draw the patched copy's icon: HX Edit's own icon (from its asset catalog) with a band reading LABEL.
// Run by tools/hxedit_patch.py (osascript -l JavaScript hxedit_icon.js <app> <out.iconset> <label>); it writes
// icon_<n>x<n>[@2x].png for iconutil. Uses only macOS's AppKit; the picture comes from the user's own HX Edit.
ObjC.import('AppKit');
function run(argv) {
  const app = argv[0], dir = argv[1], label = argv[2];
  const icon = $.NSBundle.bundleWithPath($(app)).imageForResource($('AppIcon'));
  if (icon.isNil()) throw new Error('no AppIcon in ' + app);
  $.NSFileManager.defaultManager.createDirectoryAtPathWithIntermediateDirectoriesAttributesError($(dir), true, $(), null);
  for (const pt of [16, 32, 128, 256, 512]) {
    for (const scale of [1, 2]) {
      const w = pt * scale, h = w;
      const rep = $.NSBitmapImageRep.alloc.initWithBitmapDataPlanesPixelsWidePixelsHighBitsPerSampleSamplesPerPixelHasAlphaIsPlanarColorSpaceNameBytesPerRowBitsPerPixel(
        null, w, h, 8, 4, true, false, $.NSDeviceRGBColorSpace, 0, 0);
      const ctx = $.NSGraphicsContext.graphicsContextWithBitmapImageRep(rep);
      $.NSGraphicsContext.saveGraphicsState;
      $.NSGraphicsContext.setCurrentContext(ctx);
      icon.drawInRectFromRectOperationFraction($.NSMakeRect(0, 0, w, h), $.NSZeroRect, $.NSCompositingOperationSourceOver, 1.0);
      const bw = w * 0.80, bh = h * 0.25, bx = (w - bw) / 2, by = h * 0.09;
      $.NSColor.colorWithSRGBRedGreenBlueAlpha(0.0, 0.592, 0.894, 1.0).setFill;
      $.NSBezierPath.bezierPathWithRoundedRectXRadiusYRadius($.NSMakeRect(bx, by, bw, bh), bh * 0.22, bh * 0.22).fill;
      const attrs = $.NSMutableDictionary.dictionary;
      attrs.setObjectForKey($.NSFont.boldSystemFontOfSize(bh * 0.72), $('NSFont'));     // NSFontAttributeName
      attrs.setObjectForKey($.NSColor.whiteColor, $('NSColor'));                         // NSForegroundColorAttributeName
      const s = $(label), sz = s.sizeWithAttributes(attrs);
      s.drawAtPointWithAttributes($.NSMakePoint((w - sz.width) / 2, by + (bh - sz.height) / 2), attrs);
      ctx.flushGraphics;
      $.NSGraphicsContext.restoreGraphicsState;
      const png = rep.representationUsingTypeProperties($.NSBitmapImageFileTypePNG, $.NSDictionary.dictionary);
      const name = dir + '/icon_' + pt + 'x' + pt + (scale == 2 ? '@2x' : '') + '.png';
      if (!png.writeToFileAtomically($(name), true)) throw new Error('cannot write ' + name);
    }
  }
}
