using System;
using System.Collections.Generic;
using System.Drawing;

namespace LiveTranslate
{
    // English is longer than the Chinese, Japanese or Korean it replaces. Fitted into
    // the exact box of a short or vertical sign it shrinks to a few pixels. When a
    // translation cannot be read at a comfortable size inside its source box, the
    // label grows around the same centre instead. Labels that already fit keep their
    // exact source rectangle and repair image. No windows or fonts are used here, so
    // the rules can be checked from a console.
    internal static class CaptionFit
    {
        // Estimates for the caption face (Segoe UI Semibold): average advance and line pitch per em.
        private const double GlyphWidth = 0.6, LinePitch = 1.34;
        private const int Padding = 4;

        // 1080 rows -> 14 px, 1440 -> 19 px, 2160 -> 28 px.
        internal static int ReadableFont(int displayHeight)
        {
            return Math.Max(14, Math.Min(28, (int)Math.Round(displayHeight / 77.0)));
        }

        internal static int Rows(string text, int width, int font)
        {
            int perRow = Math.Max(1, (int)(width / (GlyphWidth * font)));
            int rows = 1, used = 0;
            foreach (string word in text.Split(' '))
            {
                int length = word.Length;
                if (length == 0) continue;
                int needed = used == 0 ? length : used + 1 + length;
                if (needed <= perRow) { used = needed; continue; }
                if (used > 0) { rows++; used = 0; }
                // A word longer than one row continues on the following rows.
                while (length > perRow) { rows++; length -= perRow; }
                used = length;
            }
            return rows;
        }

        internal static bool Fits(Size box, string text, int font)
        {
            int pitch = (int)Math.Ceiling(LinePitch * font);
            if (box.Width - Padding < font || box.Height < pitch) return false;
            return Rows(text, box.Width - Padding, font) * pitch <= box.Height;
        }

        // Returns the source box unchanged when the text is readable there, when the
        // sign is cut by the captured view, or when growing would cover another label.
        internal static Rectangle Readable(Rectangle source, string text, Rectangle viewport, int font,
            IList<Rectangle> labels, int index)
        {
            if (String.IsNullOrEmpty(text) || source.Width <= 0 || source.Height <= 0 || font <= 0
                || !viewport.Contains(source) || Fits(source.Size, text, font)) return source;
            int pitch = (int)Math.Ceiling(LinePitch * font);
            int widest = Math.Min(viewport.Width, Math.Max(source.Width, 30 * font));
            int oneRow = (int)Math.Ceiling(text.Length * GlyphWidth * font) + Padding + 2;
            int width = Math.Min(widest, Math.Max(source.Width, oneRow));
            int height = Math.Max(source.Height, Rows(text, width - Padding, font) * pitch + 2);
            if (height > viewport.Height) return source;
            int left = source.Left + (source.Width - width) / 2, top = source.Top + (source.Height - height) / 2;
            left = Math.Max(viewport.Left, Math.Min(left, viewport.Right - width));
            top = Math.Max(viewport.Top, Math.Min(top, viewport.Bottom - height));
            Rectangle grown = new Rectangle(left, top, width, height);
            if (labels != null)
                for (int i = 0; i < labels.Count; i++)
                    if (i != index && grown.IntersectsWith(labels[i]))
                    {
                        Rectangle existingOverlap = Rectangle.Intersect(source, labels[i]);
                        Rectangle grownOverlap = Rectangle.Intersect(grown, labels[i]);
                        if (!existingOverlap.Contains(grownOverlap)) return source;
                    }
            return grown;
        }
    }
}
