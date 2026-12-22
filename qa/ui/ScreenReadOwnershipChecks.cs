using System;
using LiveTranslate;

// Pure console state tests. Never constructs a Form, HWND, capture engine,
// browser, worker process, audio device, or a native UI fixture.
internal static class ScreenReadOwnershipChecks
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
            var read = new ScreenReadOwnership();
            Check(!read.Pending && !read.ResumeWatch, "Manual ownership starts idle without watch intent");
            read.Begin(true, true);
            Check(read.Pending && read.ResumeWatch, "A manual read holds active watching intent");
            read.Begin(false, true);
            Check(read.Pending && read.ResumeWatch, "Repeating a read while the watcher is paused retains its resume intent");
            Check(read.Finish(true), "A completed read resumes watching that is still armed");
            Check(!read.Pending && !read.ResumeWatch, "Finishing releases the manual channel and its old intent");
            Check(!read.Finish(true), "A duplicate completion cannot restart watching twice");

            read.Begin(false, true);
            Check(read.Pending && read.ResumeWatch, "A temporarily unavailable but armed watcher retains intent");
            Check(read.Finish(true), "Empty and error outcomes can resume the same armed intent");
            read.Begin(false, false);
            Check(read.Pending && !read.ResumeWatch, "Read once leaves watching that was off without resume intent");
            Check(!read.Finish(false), "Completing a manual-only read keeps watching off");

            read.Begin(true, true);
            read.SetWatchingIntent(false);
            Check(read.Pending && !read.ResumeWatch, "Turning Watch off removes obsolete resume intent");
            Check(!read.Finish(false), "A late outcome cannot undo Watch off");
            read.Begin(false, false);
            read.SetWatchingIntent(true);
            Check(read.Pending && read.ResumeWatch, "Explicitly arming Watch during a read records the new intent");
            Check(read.Finish(true), "The new explicit Watch intent can start after the read");

            read.Begin(true, true);
            Check(!read.Finish(false), "Current armed state overrides prior active intent");
            foreach (string cause in new[] { "target change", "profile change", "cancel", "close", "worker exit", "reconnect reset" })
            {
                read.Begin(true, true);
                read.Cancel();
                Check(!read.Pending && !read.ResumeWatch && !read.Finish(true), cause + " retires all obsolete manual ownership");
            }
            read.Begin(true, true);
            read.Cancel();
            read.Begin(false, false);
            Check(!read.ResumeWatch && !read.Finish(false), "A new manual read cannot inherit intent from a cancelled target");
            Console.WriteLine("PASS " + checks + " pure manual-read ownership checks");
            return 0;
        }
        catch (Exception error) { Console.Error.WriteLine(error); return 1; }
    }
}
