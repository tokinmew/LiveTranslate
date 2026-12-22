using System;
using LiveTranslate;

// Pure console checks. Never constructs a Form, HWND, capture engine or worker.
internal static class ScreenReadingRulesChecks
{
    private static int checks;
    private static void Check(bool value, string message)
    {
        if (!value) throw new Exception(message);
        checks++;
        Console.WriteLine("PASS " + message);
    }

    private static bool Hide(bool preference = true, bool closing = false, bool application = false,
        bool armed = false, bool pending = false, bool vr = false)
    {
        return ScreenReadingRules.HideFromCapture(preference, closing, application, armed, pending, vr);
    }

    private static int Main()
    {
        try
        {
            Check(!Hide(), "An idle dashboard stays visible to screenshots");
            Check(Hide(armed: true), "Armed watching of a display leaves the dashboard out of captures");
            Check(Hide(pending: true), "A single read does the same while watching is off");
            Check(!Hide(preference: false, armed: true, pending: true), "The user's preference turns the behavior off");
            Check(!Hide(application: true, armed: true), "An application-window target needs no exclusion");
            Check(!Hide(vr: true, armed: true, pending: true), "A headset session keeps the dashboard in desktop streams");
            Check(!Hide(closing: true, armed: true), "Closing restores normal capture");
            Check(ScreenReadingRules.HanDefault("ja") == "ja" && ScreenReadingRules.HanDefault("zh") == "zh"
                && ScreenReadingRules.HanDefault("zt") == "zt", "The three kanji-only choices are kept");
            Check(ScreenReadingRules.HanDefault("auto") == "" && ScreenReadingRules.HanDefault(null) == ""
                && ScreenReadingRules.HanDefault("ko") == "" && ScreenReadingRules.HanDefault("JA") == "",
                "Anything else means decide from nearby text");
            Console.WriteLine("PASS " + checks + " pure screen-reading rule checks");
            return 0;
        }
        catch (Exception ex)
        {
            Console.Error.WriteLine("FAIL " + ex.Message);
            return 1;
        }
    }
}
