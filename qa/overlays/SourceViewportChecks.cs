using System;
using System.Collections.Generic;
using System.Drawing;
using System.Drawing.Imaging;
using System.IO;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Windows.Forms;

namespace LiveTranslate
{
    // Uses only generated pixels and HWNDs on a synthetic off-screen display.
    // It never captures an application, desktop, microphone, or playback device.
    internal static class SourceViewportChecks
    {
        [DllImport("user32.dll")] private static extern IntPtr GetForegroundWindow();
        private static int checks;
        private static readonly Rectangle Display = new Rectangle(-22500, -18500, 960, 560);
        private static readonly Color Panel = Color.FromArgb(173, 21, 28);

        private static void Verify(bool condition, string description)
        {
            if (!condition) throw new Exception(description);
            checks++;
            Console.WriteLine("PASS " + description);
        }

        private static T Field<T>(object target, string name)
        {
            return (T)target.GetType().GetField(name, BindingFlags.Instance | BindingFlags.NonPublic).GetValue(target);
        }

        private static void SetField(object target, string name, object value)
        {
            target.GetType().GetField(name, BindingFlags.Instance | BindingFlags.NonPublic).SetValue(target, value);
        }

        private static Bitmap Repair(Size size)
        {
            var image = new Bitmap(size.Width, size.Height, PixelFormat.Format32bppArgb);
            using (Graphics canvas = Graphics.FromImage(image))
            {
                canvas.Clear(Color.Transparent);
                using (var fill = new SolidBrush(Panel)) canvas.FillRectangle(fill, 0, 13, size.Width, 25);
                using (var marker = new SolidBrush(Color.FromArgb(190, 24, 151, 189)))
                    for (int x = 7; x < size.Width; x += 41) canvas.FillRectangle(marker, x, 2, 3, size.Height - 4);
            }
            return image;
        }

        private static bool SameCrop(Bitmap full, Bitmap clipped, Point from)
        {
            for (int y = 0; y < clipped.Height; y++)
                for (int x = 0; x < clipped.Width; x++)
                    if (full.GetPixel(x + from.X, y + from.Y) != clipped.GetPixel(x, y)) return false;
            return true;
        }

        private static void CheckPixels(string output)
        {
            var source = new Size(480, 52);
            var crop = new Rectangle(90, 8, 280, 30);
            var lines = new List<string> { "Kabukicho First Street" };
            using (Bitmap repair = Repair(source))
            using (var face = new Font("Segoe UI Semibold", 24, FontStyle.Regular, GraphicsUnit.Pixel))
            using (Bitmap full = CaptionSurface.Create(source, true, face, lines, 0, 1, 30, 2, 1, 96, false,
                repair, Point.Empty, Panel))
            using (Bitmap clipped = CaptionSurface.Create(crop.Size, true, face, lines, 0, 1, 30, 2, 1, 96, false,
                repair, new Point(-crop.X, -crop.Y), Panel, source))
            using (Bitmap explicitSize = CaptionSurface.Create(source, true, face, lines, 0, 1, 30, 2, 1, 96, false,
                repair, Point.Empty, Panel, source))
            using (Bitmap repairOnly = CaptionSurface.Create(crop.Size, true, null, null, 0, 0, 1, 0, 0, 96, false,
                repair, new Point(-crop.X, -crop.Y), Panel, source))
            {
                Verify(SameCrop(full, clipped, crop.Location), "Viewport crops translated glyphs and repair together without reflow or stretch");
                Verify(SameCrop(full, explicitSize, Point.Empty), "Unclipped horizontal source pixels preserve the existing rendering");
                Verify(SameCrop(repair, repairOnly, crop.Location), "Repair pixels stay aligned with the original source coordinates");
                Verify(repairOnly.GetPixel(10, 0).A == 0, "Unrepaired source pixels retain transparency");
                full.Save(Path.Combine(output, "source-full.png"), ImageFormat.Png);
                clipped.Save(Path.Combine(output, "source-viewport-crop.png"), ImageFormat.Png);
                repairOnly.Save(Path.Combine(output, "source-repair-crop.png"), ImageFormat.Png);
            }
            // Opaque fallback rendering uses the same original source glyph layout.
            using (var face = new Font("Segoe UI Semibold", 24, FontStyle.Regular, GraphicsUnit.Pixel))
            using (var full = new Bitmap(source.Width, source.Height))
            using (var clipped = new Bitmap(crop.Width, crop.Height))
            {
                using (Graphics canvas = Graphics.FromImage(full))
                    CaptionSurface.Paint(canvas, full.Size, true, face, lines, 0, 1, 30, 2, 1, 96,
                        false, null, Point.Empty, Panel, true, source, Point.Empty);
                using (Graphics canvas = Graphics.FromImage(clipped))
                    CaptionSurface.Paint(canvas, clipped.Size, true, face, lines, 0, 1, 30, 2, 1, 96,
                        false, null, Point.Empty, Panel, true, source, new Point(-crop.X, -crop.Y));
                Verify(SameCrop(full, clipped, crop.Location), "Driver fallback clips the same glyph layout as the layered source surface");
            }
        }

        private static string EncodedRepair(Size size)
        {
            using (Bitmap image = Repair(size))
            using (var bytes = new MemoryStream())
            {
                image.Save(bytes, ImageFormat.Png);
                return Convert.ToBase64String(bytes.ToArray());
            }
        }

        private static void CheckNativeSource()
        {
            var source = new Rectangle(Display.Left + 100, Display.Top + 80, 480, 52);
            var viewport = new Rectangle(source.Left + 90, source.Top + 8, 280, 30);
            string repair = EncodedRepair(source.Size);
            IntPtr foreground = GetForegroundWindow();
            using (var window = new CaptionOverlay(delegate { return Display; }, true))
            {
                window.PresentSource("Kabukicho First Street", source, repair, Panel, source);
                Verify(window.Showing && window.Bounds == source, "Full source label stays at the measured physical source box");
                float font = Field<Font>(window, "face").Size;
                string wrapped = String.Join("|", Field<List<string>>(window, "lines").ToArray());
                window.PresentSource("Kabukicho First Street", source, repair, Panel, viewport);
                Verify(window.Showing && window.Bounds == viewport && window.SourceTarget == source,
                    "Partial viewport clips the native label and retains its original source box");
                Verify(Field<Font>(window, "face").Size == font
                    && String.Join("|", Field<List<string>>(window, "lines").ToArray()) == wrapped,
                    "Partial visibility does not shrink or rewrap the translation");
                Verify(Field<Bitmap>(window, "cover") != null && Field<Bitmap>(window, "cover").Size == source.Size,
                    "Repair decoding still validates the original source dimensions");
                var shifted = new Rectangle(viewport.Left + 15, viewport.Top, viewport.Width, viewport.Height);
                window.PresentSource("Kabukicho First Street", source, repair, Panel, shifted);
                Verify(window.Bounds == shifted, "A same-size viewport move updates the label's visible position");
                // Simulate a successful display-affinity driver: visible-pixel
                // capture still needs a stronger physical hide.
                SetField(window, "exclusionWorks", true);
                Verify(window.SetCapturePaused(true, true) && !window.Showing,
                    "Forced capture pause hides the source HWND even when display affinity works");
                window.SetCapturePaused(true);
                window.PresentSource("Kabukicho First Street", source, repair, Panel, viewport);
                Verify(!window.Showing, "Repeated pause and fresh source results cannot undo a forced hide");
                Verify(window.SetCapturePaused(false) && window.Showing,
                    "Ending a forced capture pause restores the valid source label");
                window.PresentSource("Kabukicho First Street", source, repair, Panel,
                    new Rectangle(source.Right + 1, source.Top, 120, source.Height));
                Verify(!window.Showing && window.CaptionText.Length == 0,
                    "A source wholly outside its viewport clears the old label");
            }
            Verify(GetForegroundWindow() == foreground, "Synthetic native source labels and capture pauses preserve foreground focus");
        }

        private static Dictionary<string, object> Region(Rectangle source)
        {
            return new Dictionary<string, object> {
                {"text", "Kabukicho First Street"}, {"left", source.Left}, {"top", source.Top},
                {"width", source.Width}, {"height", source.Height}, {"background_rgb", 0xad151c}
            };
        }

        private static void CheckLayer()
        {
            var source = new Rectangle(Display.Left + 30, Display.Top + 100, 480, 52);
            var viewport = new Rectangle(Display.Left + 100, Display.Top + 80, 300, 100);
            var rows = new[] { Region(source), Region(new Rectangle(viewport.Right + 5, source.Top, 90, 25)) };
            IntPtr foreground = GetForegroundWindow();
            using (var layer = new ScreenCaptionLayer(delegate { return Display; }))
            {
                layer.Present(rows, "", viewport, false, true);
                Rectangle expected = Rectangle.Intersect(source, viewport);
                Verify(layer.VisibleBounds.Length == 1 && layer.VisibleBounds[0] == expected,
                    "Layer rejects outside regions and clips a partial sign to the captured viewport");
                Verify(Field<List<CaptionOverlay>>(layer, "windows")[0].SourceTarget == source,
                    "Layer preserves negative-origin physical source geometry");
                Verify(layer.BeginCapturePause(true) && layer.VisibleBounds.Length == 0,
                    "Layer forwards forced physical capture pauses");
                layer.Clear();
                layer.Present(rows, "", viewport, false, true);
                Verify(layer.VisibleBounds.Length == 0, "New labels remain hidden while their capture lease is forced");
                layer.EndCapturePause();
                Verify(layer.VisibleBounds.Length == 1 && layer.VisibleBounds[0] == expected,
                    "Layer restores only the current valid viewport after capture");
                layer.Present(rows, "", Rectangle.Empty, false, true);
                Verify(layer.VisibleBounds.Length == 0, "An empty sampled viewport clears earlier labels");
                layer.BeginCapturePause(true);
                layer.Present(new[] { Region(source), Region(new Rectangle(source.Left, source.Top + 80, 150, 30)) },
                    "", Display, false, true);
                Verify(layer.VisibleBounds.Length == 0, "Newly allocated source HWNDs inherit the forced pause");
                layer.EndCapturePause();
                Verify(layer.VisibleBounds.Length == 2, "Newly allocated valid labels restore after the capture ends");
                layer.Clear();
                Verify(layer.VisibleBounds.Length == 0, "Clearing the layer removes all displayed source labels");
            }
            Verify(GetForegroundWindow() == foreground, "Layer viewport and pause checks preserve foreground focus");
        }

        [STAThread]
        private static int Main(string[] args)
        {
            try
            {
                if (args.Length != 1) throw new ArgumentException("Supply the fixture output directory.");
                Directory.CreateDirectory(args[0]);
                Application.EnableVisualStyles();
                CheckPixels(args[0]);
                CheckNativeSource();
                CheckLayer();
                Console.WriteLine("PASS " + checks + " source viewport checks");
                return 0;
            }
            catch (Exception error) { Console.Error.WriteLine(error); return 1; }
        }
    }
}
