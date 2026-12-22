using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.Runtime.InteropServices;
using System.Windows.Forms;

namespace LiveTranslate
{
    // Pure decisions for screen reading, kept free of windows so they can be checked from a console.
    internal static class ScreenReadingRules
    {
        // Our dashboard normally blocks whatever is behind it, so on one monitor the
        // text being read is hidden by the very window showing its translation.
        // Asking Windows to leave the dashboard out of captures removes that
        // conflict. A headset user who views the desktop through a streaming
        // app needs the dashboard to stay in that stream, so VR suspends it.
        internal static bool HideFromCapture(bool preference, bool closing, bool applicationTarget,
            bool watchingArmed, bool readPending, bool vrSessionActive)
        {
            if (!preference || closing || applicationTarget || vrSessionActive) return false;
            return watchingArmed || readPending;
        }

        internal static string HanDefault(string code)
        {
            return code == "ja" || code == "zh" || code == "zt" ? code : "";
        }
    }

    // A brief outline around the area that is about to be read. With several
    // monitors, "Read once" reads the chosen target, which may not be the
    // screen the user is looking at; the outline makes that visible at once.
    // It is click-through, never takes focus and is left out of captures.
    internal sealed class CaptureCue : Form
    {
        private static readonly Color Clear = Color.FromArgb(1, 2, 3);
        private readonly Timer life = new Timer { Interval = 900 };
        [DllImport("user32.dll")] private static extern bool SetWindowDisplayAffinity(IntPtr hwnd, uint affinity);
        [DllImport("user32.dll")] private static extern bool GetWindowDisplayAffinity(IntPtr hwnd, out uint affinity);
        [DllImport("user32.dll")] private static extern bool SetWindowPos(IntPtr hwnd, IntPtr insertAfter, int x, int y, int cx, int cy, uint flags);

        internal CaptureCue()
        {
            Text = "Live Translate capture area";
            FormBorderStyle = FormBorderStyle.None;
            StartPosition = FormStartPosition.Manual;
            ShowInTaskbar = false;
            AutoScaleMode = AutoScaleMode.None;
            BackColor = Clear;
            TransparencyKey = Clear;
            TabStop = false;
            SetStyle(ControlStyles.UserPaint | ControlStyles.AllPaintingInWmPaint | ControlStyles.OptimizedDoubleBuffer, true);
            life.Tick += delegate { Retire(); };
        }

        protected override bool ShowWithoutActivation { get { return true; } }
        protected override CreateParams CreateParams
        {
            get
            {
                CreateParams cp = base.CreateParams;
                cp.ExStyle &= ~0x00040000;                                   // not an application window
                cp.ExStyle |= 0x08000000 | 0x00000080 | 0x00000020 | 0x00000008; // no-activate, tool, click-through, topmost
                return cp;
            }
        }

        protected override void WndProc(ref Message m)
        {
            if (m.Msg == 0x0084) { m.Result = new IntPtr(-1); return; } // HTTRANSPARENT
            if (m.Msg == 0x0021) { m.Result = new IntPtr(3); return; }  // MA_NOACTIVATE
            base.WndProc(ref m);
        }

        protected override void OnPaint(PaintEventArgs e)
        {
            e.Graphics.Clear(Clear);
            int edge = Math.Max(4, Math.Min(Width, Height) / 180);
            using (Pen pen = new Pen(WindowTheme.Accent, edge))
            {
                pen.Alignment = System.Drawing.Drawing2D.PenAlignment.Inset;
                e.Graphics.DrawRectangle(pen, 0, 0, Width - 1, Height - 1);
            }
        }

        // The outline is shown and hidden natively. WinForms never saw it shown,
        // so Form.Hide() would do nothing and leave it on screen.
        internal void Retire()
        {
            life.Stop();
            if (IsDisposed || Disposing || !IsHandleCreated) return;
            // NOSIZE | NOMOVE | NOZORDER | NOACTIVATE | HIDEWINDOW | NOOWNERZORDER
            SetWindowPos(Handle, IntPtr.Zero, 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0004 | 0x0010 | 0x0080 | 0x0200);
        }

        // Returns false, showing nothing, where Windows cannot keep this window out of captures.
        internal bool Flash(Rectangle area)
        {
            if (IsDisposed || Disposing || area.Width < 16 || area.Height < 16) return false;
            IntPtr handle = Handle;
            uint applied;
            if (!SetWindowDisplayAffinity(handle, 0x11) || !GetWindowDisplayAffinity(handle, out applied) || applied != 0x11)
                return false;
            life.Stop();
            // SHOWWINDOW | NOACTIVATE | NOOWNERZORDER, placed in physical pixels above other windows.
            SetWindowPos(handle, new IntPtr(-1), area.X, area.Y, area.Width, area.Height, 0x0040 | 0x0010 | 0x0200);
            Invalidate();
            life.Start();
            return true;
        }

        protected override void Dispose(bool disposing)
        {
            if (disposing) life.Dispose();
            base.Dispose(disposing);
        }
    }

    internal sealed partial class MainForm
    {
        private const uint CaptureAffinityNone = 0, CaptureAffinityExclude = 0x11;
        private CaptureCue captureCue;

        private void ShowCaptureCue()
        {
            if (closing || IsDisposed || Disposing) return;
            try
            {
                // An application target is already named by its window, and the
                // visible-application mode treats any window above it as cover.
                if (captureApplication != null)
                {
                    if (captureCue != null) captureCue.Retire();
                    return;
                }
                Rectangle area = CaptureBounds();
                if (area.IsEmpty) return;
                if (captureCue == null || captureCue.IsDisposed)
                {
                    captureCue = new CaptureCue();
                    CaptureCue owned = captureCue;
                    Disposed += delegate { if (!owned.IsDisposed) owned.Dispose(); };
                }
                captureCue.Flash(area);
            }
            catch (Exception) { }   // A visual hint must never stop a read.
        }

        [DllImport("user32.dll", EntryPoint = "SetWindowDisplayAffinity")]
        private static extern bool SetCaptureAffinity(IntPtr window, uint affinity);
        [DllImport("user32.dll", EntryPoint = "GetWindowDisplayAffinity")]
        private static extern bool GetCaptureAffinity(IntPtr window, out uint affinity);

        private bool readBehindWindow = true, sceneReaderInstalled;
        private string hanDefault = "";
        private CheckBox readBehindOption;
        private ComboBox hanDefaultChoice;
        private Button sceneReaderButton;
        private Process sceneReaderSetup;
        private DateTime vrCheckedUtc;
        private bool vrSessionSeen;

        private string ScreenReadingPreferenceFile
        { get { return Path.Combine(AppDomain.CurrentDomain.BaseDirectory, "config", "screen-reading.json"); } }

        private void LoadScreenReadingPreferences()
        {
            try
            {
                if (File.Exists(ScreenReadingPreferenceFile) && new FileInfo(ScreenReadingPreferenceFile).Length <= 2048)
                {
                    var saved = json.Deserialize<Dictionary<string, object>>(File.ReadAllText(ScreenReadingPreferenceFile));
                    if (saved != null)
                    {
                        object behind;
                        if (saved.TryGetValue("read_behind_window", out behind) && behind is bool) readBehindWindow = (bool)behind;
                        hanDefault = ScreenReadingRules.HanDefault(Value(saved, "han_default"));
                    }
                }
            }
            catch (Exception) { }
            if (readBehindOption != null) readBehindOption.Checked = readBehindWindow;
            if (hanDefaultChoice != null) SelectCode(hanDefaultChoice, hanDefault == "" ? "auto" : hanDefault);
        }

        private void SaveScreenReadingPreferences()
        {
            try
            {
                Directory.CreateDirectory(Path.GetDirectoryName(ScreenReadingPreferenceFile));
                File.WriteAllText(ScreenReadingPreferenceFile,
                    json.Serialize(Dict("read_behind_window", readBehindWindow, "han_default", hanDefault)));
            }
            catch (Exception) { SetStatus("Screen reading preferences apply to this session; they could not be saved."); }
        }

        private Control BuildHanDefaultChoice()
        {
            hanDefaultChoice = Combo();
            hanDefaultChoice.AccessibleName = "Language of kanji-only text under Auto";
            hanDefaultChoice.Items.Add(new Choice("auto", "Decide from nearby text"));
            hanDefaultChoice.Items.Add(new Choice("ja", "Japanese"));
            hanDefaultChoice.Items.Add(new Choice("zh", "Chinese (Simplified)"));
            hanDefaultChoice.Items.Add(new Choice("zt", "Chinese (Traditional)"));
            hanDefaultChoice.SelectedIndex = 0;
            return hanDefaultChoice;
        }

        private Control BuildWindowOptions(CheckBox keepOnTop)
        {
            TableLayoutPanel row = Rows(26, 26, 42);
            keepOnTop.Dock = DockStyle.None;
            keepOnTop.Margin = new Padding(0, 2, 0, 0);
            readBehindOption = new CaptionOption
            {
                Text = "Read text behind this window",
                ForeColor = ink, AutoSize = true, Margin = new Padding(0, 2, 0, 0), Checked = readBehindWindow,
                AccessibleDescription = "While watching a display or area, LiveTranslate is left out of screen captures so it does not cover the text. It is also left out of screenshots and screen sharing during that time."
            };
            Label hint = Note("While reading, hides this app from screenshots and screen sharing.", muted);
            hint.AutoEllipsis = false;
            hint.TextAlign = ContentAlignment.TopLeft;
            hint.Margin = new Padding(0, 2, 0, 0);
            row.Controls.Add(keepOnTop, 0, 0);
            row.Controls.Add(readBehindOption, 0, 1);
            row.Controls.Add(hint, 0, 2);
            return row;
        }

        // Called when Settings closes. Returns true when the screen request must be rebuilt.
        private bool ApplyScreenReadingSettings()
        {
            bool behind = readBehindOption == null ? readBehindWindow : readBehindOption.Checked;
            string han = hanDefaultChoice == null ? hanDefault : ScreenReadingRules.HanDefault(SelectedCode(hanDefaultChoice));
            bool rebuild = han != hanDefault;
            if (behind == readBehindWindow && !rebuild) return false;
            readBehindWindow = behind;
            hanDefault = han;
            SaveScreenReadingPreferences();
            UpdateCaptureExclusion();
            return rebuild;
        }

        private bool VrSessionActive()
        {
            if (nativeVrOverlay != null && nativeVrOverlay.IsRunning) return true;
            // Looking up processes is not free; a headset session does not start and stop every second.
            if ((DateTime.UtcNow - vrCheckedUtc).TotalSeconds >= 5)
            {
                vrCheckedUtc = DateTime.UtcNow;
                try { vrSessionSeen = SteamVrOverlayApi.IsSteamVrRunning(); }
                catch (Exception) { vrSessionSeen = false; }
            }
            return vrSessionSeen;
        }

        private static bool ExcludedFromCapture(Form window)
        {
            uint applied;
            return window != null && !window.IsDisposed && window.IsHandleCreated
                && GetCaptureAffinity(window.Handle, out applied) && applied == CaptureAffinityExclude;
        }

        private void UpdateCaptureExclusion()
        {
            bool hide = ScreenReadingRules.HideFromCapture(readBehindWindow, closing, captureApplication != null,
                screenArmed && connected, oneShotPending, VrSessionActive());
            // Inspect each window's native state on every call. Settings may be
            // created while watching, and a failed restore must be retried.
            bool changed = false;
            foreach (Form window in new Form[] { this, settingsForm })
            {
                if (window == null || window.IsDisposed || !window.IsHandleCreated) continue;
                if (ExcludedFromCapture(window) == hide) continue;
                // Older Windows versions refuse this flag. The worker then masks
                // our windows exactly as before, so a failure changes nothing.
                changed |= SetCaptureAffinity(window.Handle, hide ? CaptureAffinityExclude : CaptureAffinityNone);
            }
            // The next composed frame carries the change. Wait for it once so a
            // read requested in the same instant does not sample the old frame.
            if (changed && hide) try { DwmFlush(); } catch (Exception) { }
        }

        private void HandleSceneReaderStatus(Dictionary<string, object> message)
        {
            object value;
            var state = message.TryGetValue("scene_reader", out value) ? value as Dictionary<string, object> : null;
            sceneReaderInstalled = state != null && Flag(state, "installed");
            string problem = state == null ? "" : Value(state, "error");
            if (sceneReaderButton != null)
                sceneReaderButton.Text = sceneReaderInstalled ? "Installed · verify" : "Install text reader…";
            if (problem != "")
                SetStatus("The photo and game text reader stopped (" + problem + "). The classic reader is in use; reinstall the reader in Language files.");
        }

        private void InstallSceneReader(object sender, EventArgs e)
        {
            string root = AppDomain.CurrentDomain.BaseDirectory;
            string runtime = Path.Combine(root, "runtime", "python.exe");
            string script = Path.Combine(root, "backend", "extra_scene_reader.py");
            try
            {
                if (sceneReaderSetup != null && !sceneReaderSetup.HasExited)
                {
                    MessageBox.Show(settingsForm, "The text reader installer is already open.", "Photo and game text reader", MessageBoxButtons.OK, MessageBoxIcon.Information);
                    return;
                }
                if (!File.Exists(runtime) || !File.Exists(script))
                {
                    MessageBox.Show(settingsForm, "Install or repair the local components, then reopen Language files.", "Photo and game text reader", MessageBoxButtons.OK, MessageBoxIcon.Information);
                    return;
                }
                string explanation = "Install the photo and game text reader?\r\n\r\n" +
                    "It finds text anywhere in a picture before reading it, so signs in photos, game and VR text and whole web pages are read far more reliably than with the classic reader. It covers Chinese, Japanese and Korean. Other languages keep using the classic reader.\r\n\r\n" +
                    "The installer downloads one 26 MiB package from PyPI, checks its pinned identity, keeps two model files (31 MiB, Apache-2.0 licence) in LiveTranslate's own folder and scans them with Microsoft Defender. No restart is needed.";
                if (MessageBox.Show(settingsForm, explanation, "Photo and game text reader", MessageBoxButtons.YesNo, MessageBoxIcon.Question, MessageBoxDefaultButton.Button1) != DialogResult.Yes) return;
                if (sceneReaderSetup != null) sceneReaderSetup.Dispose();
                sceneReaderSetup = null;
                sceneReaderSetup = Process.Start(new ProcessStartInfo(runtime, "-I -B -X utf8 \"" + script + "\" --pause")
                {
                    UseShellExecute = true, WorkingDirectory = root, WindowStyle = ProcessWindowStyle.Normal
                });
                if (sceneReaderSetup != null)
                {
                    sceneReaderSetup.EnableRaisingEvents = true;
                    sceneReaderSetup.Exited += delegate { Ui(delegate { if (!closing && connected) Send("status", null); }); };
                }
            }
            catch (Exception ex)
            {
                MessageBox.Show(settingsForm, ex.Message, "Photo and game text reader", MessageBoxButtons.OK, MessageBoxIcon.Error);
            }
        }
    }
}
