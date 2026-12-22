using System;
using System.Collections.Generic;
using System.Drawing;
using LiveTranslate;

// Pure console checks for readable source labels. Never constructs a Form, HWND or font.
internal static class CaptionFitChecks
{
    private static int checks;
    private static void Check(bool value, string message)
    {
        if (!value) throw new Exception(message);
        checks++;
        Console.WriteLine("PASS " + message);
    }

    private static int Main()
    {
        try
        {
            Rectangle view = new Rectangle(-1920, 0, 1920, 1080);
            int font = CaptionFit.ReadableFont(1080);
            Check(font == 14 && CaptionFit.ReadableFont(1440) == 19 && CaptionFit.ReadableFont(2160) == 28
                && CaptionFit.ReadableFont(600) == 14 && CaptionFit.ReadableFont(4320) == 28,
                "Readable size follows the display and stays within 14 to 28 pixels");

            Rectangle arch = new Rectangle(-1598, 449, 323, 57);
            Check(CaptionFit.Readable(arch, "Kabuki-cho Main Street", view, font, null, 0) == arch,
                "A sign whose English fits keeps its exact source box and repair image");
            Rectangle fixture = new Rectangle(-1890, 100, 480, 52);
            Check(CaptionFit.Readable(fixture, "Kabukicho First Street", view, font, null, 0) == fixture,
                "The existing viewport fixture is unchanged");

            Rectangle column = new Rectangle(-1781, 730, 26, 84);
            Rectangle grown = CaptionFit.Readable(column, "Theater Street", view, font, null, 0);
            Check(grown != column && grown.Width >= 14 * 8 && grown.Height >= column.Height,
                "A narrow vertical sign grows wide enough to read its English on one row");
            Check(Math.Abs((grown.Left + grown.Right) - (column.Left + column.Right)) <= 1
                && Math.Abs((grown.Top + grown.Bottom) - (column.Top + column.Bottom)) <= 1,
                "The grown label stays centred on its sign");
            Check(CaptionFit.Fits(grown.Size, "Theater Street", font), "The grown box fits the text at the readable size");

            Rectangle small = new Rectangle(-1134, 327, 59, 22);
            Rectangle label = CaptionFit.Readable(small, "Komatsu Building", view, font, null, 0);
            Check(label.Contains(small) && CaptionFit.Fits(label.Size, "Komatsu Building", font),
                "A small horizontal label grows around its source");

            Rectangle subtitle = new Rectangle(-1500, 900, 300, 20);
            string sentence = "The next train to the airport leaves from platform four in three minutes, please hurry.";
            Rectangle block = CaptionFit.Readable(subtitle, sentence, view, font, null, 0);
            Check(block.Width <= 30 * font && block.Height > subtitle.Height && CaptionFit.Fits(block.Size, sentence, font),
                "A long sentence wraps to several rows instead of one very wide strip");

            Rectangle corner = new Rectangle(-30, 1060, 26, 18);
            Rectangle kept = CaptionFit.Readable(corner, "Emergency exit", view, font, null, 0);
            Check(view.Contains(kept) && kept.Right == view.Right && kept.Bottom == view.Bottom,
                "A label at the edge grows inward and stays inside the captured view");

            Rectangle cut = new Rectangle(-1930, 500, 26, 84);
            Check(CaptionFit.Readable(cut, "Theater Street", view, font, null, 0) == cut,
                "A sign cut by the captured view keeps its exact clipped box");

            var labels = new List<Rectangle> { column, new Rectangle(-1745, 750, 120, 30) };
            Check(CaptionFit.Readable(column, "Theater Street", view, font, labels, 0) == column,
                "A label never grows over a neighbouring label");
            labels[1] = new Rectangle(column.Right - 1, 750, 120, 30);
            Check(CaptionFit.Readable(column, "Theater Street", view, font, labels, 0) == column,
                "An existing one-pixel overlap does not permit covering more of the neighbour");
            labels[1] = new Rectangle(column.Left + 2, column.Top + 2, 1, 1);
            Check(CaptionFit.Readable(column, "Theater Street", view, font, labels, 0) == grown,
                "Growth is allowed when an existing overlap gains no new neighbour pixels");
            labels[1] = new Rectangle(-1300, 750, 120, 30);
            Check(CaptionFit.Readable(column, "Theater Street", view, font, labels, 0) == grown,
                "A distant neighbour does not block growth");

            Check(CaptionFit.Rows("Exit", 200, 14) == 1 && CaptionFit.Rows("one two three four", 60, 14) >= 2
                && CaptionFit.Rows("Supercalifragilistic", 40, 14) >= 5,
                "Row estimate wraps at spaces and splits a word longer than a row");
            Rectangle tiny = new Rectangle(-1000, 10, 400, 30);
            Check(CaptionFit.Readable(tiny, sentence + " " + sentence + " " + sentence + " " + sentence + " " + sentence
                + " " + sentence + " " + sentence + " " + sentence, new Rectangle(-1100, 0, 600, 60), font, null, 0) == tiny,
                "Text that cannot fit the captured view at all keeps the source box");
            Check(CaptionFit.Readable(column, "", view, font, null, 0) == column
                && CaptionFit.Readable(Rectangle.Empty, "Exit", view, font, null, 0) == Rectangle.Empty,
                "Empty text or geometry is returned unchanged");
            Console.WriteLine("PASS " + checks + " pure caption-fit checks");
            return 0;
        }
        catch (Exception ex)
        {
            Console.Error.WriteLine("FAIL " + ex.Message);
            return 1;
        }
    }
}
