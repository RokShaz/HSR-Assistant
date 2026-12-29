// HSR-Auto PC-only host. Uses the Windows-provided RDP ActiveX control and
// Task Scheduler COM API, without importing any external host implementation.
using System;
using System.ComponentModel;
using System.Diagnostics;
using System.Drawing;
using System.Globalization;
using System.IO;
using System.Net;
using System.Net.Sockets;
using System.Runtime.InteropServices;
using System.Security.Principal;
using System.Text;
using System.Threading;
using System.Windows.Forms;

namespace HsrBackground
{
    // Public Microsoft IMsRdpExtendedSettings ABI (mstscax.dll).
    [ComImport, Guid("302D8188-0052-4807-806A-362B628F9AC5"),
     InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    interface RdpProperties
    {
        void put_Property([MarshalAs(UnmanagedType.BStr)] string name, [In, MarshalAs(UnmanagedType.Struct)] ref object value);
        [return: MarshalAs(UnmanagedType.Struct)]
        object get_Property([MarshalAs(UnmanagedType.BStr)] string name);
    }

    static class Native
    {
        [DllImport("wtsapi32.dll", SetLastError = true)]
        internal static extern bool WTSGetChildSessionId(out uint id);
        [DllImport("wtsapi32.dll", SetLastError = true)]
        internal static extern bool WTSIsChildSessionsEnabled(out bool enabled);
        [DllImport("wtsapi32.dll", SetLastError = true)]
        internal static extern bool WTSEnableChildSessions(bool enabled);
        [DllImport("kernel32.dll")]
        internal static extern uint WTSGetActiveConsoleSessionId();
        [DllImport("kernel32.dll")]
        internal static extern ulong GetTickCount64();
        [DllImport("wtsapi32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
        static extern bool WTSQuerySessionInformation(IntPtr server, uint id, int info,
            out IntPtr buffer, out uint bytes);
        [DllImport("wtsapi32.dll")]
        static extern void WTSFreeMemory(IntPtr buffer);

        internal static uint Child()
        {
            uint id;
            if (!WTSGetChildSessionId(out id))
                throw new Win32Exception(Marshal.GetLastWin32Error(), "無法查詢本機子會話");
            return id;
        }

        internal static bool Active(uint id)
        {
            IntPtr p; uint bytes;
            if (!WTSQuerySessionInformation(IntPtr.Zero, id, 8, out p, out bytes)) return false;
            try { return p != IntPtr.Zero && bytes >= 4 && Marshal.ReadInt32(p) == 0; }
            finally { if (p != IntPtr.Zero) WTSFreeMemory(p); }
        }

        static string ReadText(uint id, int field)
        {
            IntPtr p; uint bytes;
            if (!WTSQuerySessionInformation(IntPtr.Zero, id, field, out p, out bytes))
                throw new InvalidOperationException("無法核對子會話登入帳戶");
            try { return (p != IntPtr.Zero && bytes >= 2) ? Marshal.PtrToStringUni(p) : ""; }
            finally { if (p != IntPtr.Zero) WTSFreeMemory(p); }
        }

        internal static bool SameAccount(uint parent, uint child)
        {
            string name = ReadText(parent, 5);
            return !String.IsNullOrEmpty(name) &&
                String.Equals(name, ReadText(child, 5), StringComparison.OrdinalIgnoreCase) &&
                String.Equals(ReadText(parent, 7), ReadText(child, 7), StringComparison.OrdinalIgnoreCase);
        }

        internal static bool HostIsParentUser(uint id)
        {
            string name = ReadText(id, 5), domain = ReadText(id, 7);
            if (String.IsNullOrEmpty(name)) return false;
            try
            {
                NTAccount account = String.IsNullOrEmpty(domain) ? new NTAccount(name) : new NTAccount(domain, name);
                var sid = (SecurityIdentifier)account.Translate(typeof(SecurityIdentifier));
                return sid.Equals(WindowsIdentity.GetCurrent().User);
            }
            catch (IdentityNotMappedException) { return false; }
        }

        internal static bool LocalParent(uint parent)
        {
            return parent > 0 && parent != UInt32.MaxValue && WTSGetActiveConsoleSessionId() == parent;
        }
    }

    static class Protocol
    {
        internal static bool Target(uint parent, uint child, uint actual)
        {
            return parent > 0 && parent != UInt32.MaxValue && child > 0 &&
                child != UInt32.MaxValue && child != parent && child == actual;
        }

        internal static string Lease(string token, int pid, uint parent, uint child, ulong ticks, string state)
        {
            return String.Join("|", new string[] {"HSR1", token,
                pid.ToString(CultureInfo.InvariantCulture), parent.ToString(CultureInfo.InvariantCulture),
                child.ToString(CultureInfo.InvariantCulture), ticks.ToString(CultureInfo.InvariantCulture), state});
        }

        internal static bool ReadStatus(string data, string token, uint child, out int pid, out string outcome)
        {
            pid = 0; outcome = "";
            if (data == null || data.Length > 255) return false;
            string[] fields = data.Trim().Split('|');
            uint id;
            if (fields.Length != 5 || fields[0] != "HSR1" || fields[1] != token ||
                !UInt32.TryParse(fields[2], NumberStyles.None, CultureInfo.InvariantCulture, out id) ||
                id != child || !Int32.TryParse(fields[3], NumberStyles.None, CultureInfo.InvariantCulture, out pid) ||
                pid <= 0) return false;
            outcome = fields[4];
            return outcome == "" || outcome == "stopped" || outcome == "failed";
        }

        // Windows argv quoting, including spaces, quotes and a terminal slash.
        internal static string Quote(string value)
        {
            StringBuilder b = new StringBuilder("\"");
            int slash = 0;
            foreach (char c in value)
            {
                if (c == '\\') { slash++; continue; }
                if (c == '"') { b.Append('\\', slash * 2 + 1); b.Append(c); }
                else { b.Append('\\', slash); b.Append(c); }
                slash = 0;
            }
            b.Append('\\', slash * 2); b.Append('"');
            return b.ToString();
        }

        internal static string ServerArgs(string root, uint child, string token)
        {
            return Quote(Path.Combine(root, "app", "server.py")) + " --child-session " +
                child.ToString(CultureInfo.InvariantCulture) + " --managed-token " + token + " --quiet";
        }

        internal static bool PortFree()
        {
            TcpListener listener = new TcpListener(IPAddress.Loopback, 8720);
            try { listener.ExclusiveAddressUse = true; listener.Start(); return true; }
            catch (SocketException) { return false; }
            finally { listener.Stop(); }
        }

        internal static int SelfTest()
        {
            string token = "0123456789abcdef0123456789abcdef";
            int pid; string outcome;
            if (!Target(1, 3, 3) || Target(1, 1, 1) || Target(1, 3, 4) ||
                Target(1, UInt32.MaxValue, UInt32.MaxValue) || Target(0, 3, 3)) return 11;
            if (Lease(token, 123, 1, 3, 42, "hold") != "HSR1|" + token + "|123|1|3|42|hold") return 12;
            if (!ReadStatus("HSR1|" + token + "|3|123|", token, 3, out pid, out outcome) ||
                pid != 123 || outcome != "") return 13;
            if (ReadStatus("HSR1|wrong|3|123|", token, 3, out pid, out outcome) ||
                ReadStatus("HSR1|" + token + "|4|123|", token, 3, out pid, out outcome) ||
                ReadStatus("HSR1|" + token + "|3|0|", token, 3, out pid, out outcome)) return 14;
            if (!ReadStatus("HSR1|" + token + "|3|123|stopped", token, 3, out pid, out outcome) ||
                outcome != "stopped") return 15;
            if (Quote("C:\\a b\\") != "\"C:\\a b\\\\\"" ||
                !ServerArgs("C:\\HSR Repo", 3, token).Contains("--child-session 3 --managed-token " + token)) return 16;
            return 0;
        }
    }

    // The Windows control owns its own connection and displays the preview.
    sealed class Preview : AxHost
    {
        // MsRdpClient9NotSafeForScripting, built into supported Windows clients.
        internal const string ClassId = "8B918B82-7985-4C24-89DF-C33AD2BBFBCD";
        internal Preview() : base(ClassId) { }
        internal object ControlObject { get { return GetOcx(); } }

        internal static void Configure(object control)
        {
            var properties = (RdpProperties)control;
            object value = true;
            properties.put_Property("ConnectToChildSession", ref value);
            if (!Convert.ToBoolean(properties.get_Property("ConnectToChildSession")))
                throw new InvalidOperationException("Windows 未確認回送子會話模式");
            dynamic client = control;
            client.Server = "localhost";
            client.DesktopWidth = 1280; client.DesktopHeight = 720; client.ColorDepth = 32;
            dynamic settings = client.AdvancedSettings9;
            // Keep authentication at the Windows default, with no credential input.
            settings.RedirectClipboard = false;
            settings.RedirectDrives = false;
            settings.RedirectPrinters = false;
            settings.RedirectPorts = false;
            settings.RedirectSmartCards = false;
            settings.EnableAutoReconnect = false;
            settings.SmartSizing = true;
        }

        internal static int Probe()
        {
            object control = null;
            try
            {
                // This never calls Connect, enables Child Sessions, or registers a task.
                control = Activator.CreateInstance(Type.GetTypeFromCLSID(new Guid(ClassId), true));
                Configure(control);
                dynamic scheduler = Activator.CreateInstance(Type.GetTypeFromProgID("Schedule.Service", true));
                scheduler.Connect();
                dynamic definition = scheduler.NewTask(0);
                if (Convert.ToInt32(definition.Triggers.Count) != 0) return 22;
                return 0;
            }
            catch (Exception ex) { return ex is COMException ? 21 : 23; }
            finally { if (control != null && Marshal.IsComObject(control)) Marshal.ReleaseComObject(control); }
        }
    }

    // A uniquely named demand-only task, with the existing interactive user token.
    // No password, boot/login triggers, SYSTEM principal or persistent service.
    sealed class LaunchTask : IDisposable
    {
        dynamic folder;
        dynamic registered;
        string name;
        internal LaunchTask(string root, string python, uint session, string token)
        {
            dynamic service = Activator.CreateInstance(Type.GetTypeFromProgID("Schedule.Service", true));
            service.Connect();
            folder = service.GetFolder("\\");
            name = "HSRAuto-Background-" + token;
            dynamic definition = service.NewTask(0);
            string user = WindowsIdentity.GetCurrent().Name;
            definition.RegistrationInfo.Description = "HSR-Auto 單次本機子會話啟動（沒有觸發程序）";
            definition.Principal.UserId = user;
            definition.Principal.LogonType = 3; // TASK_LOGON_INTERACTIVE_TOKEN
            definition.Principal.RunLevel = 1;  // TASK_RUNLEVEL_HIGHEST; host already elevated
            definition.Settings.AllowDemandStart = true;
            definition.Settings.StartWhenAvailable = false;
            definition.Settings.DisallowStartIfOnBatteries = false;
            definition.Settings.StopIfGoingOnBatteries = false;
            definition.Settings.ExecutionTimeLimit = "PT12H";
            definition.Settings.MultipleInstances = 2; // IgnoreNew
            dynamic action = definition.Actions.Create(0);
            action.Path = python;
            action.Arguments = Protocol.ServerArgs(root, session, token);
            action.WorkingDirectory = root;
            try
            {
                registered = folder.RegisterTaskDefinition(name, definition, 2, user, null, 3, null);
                // TASK_RUN_USE_SESSION_ID (4), never fall back to Run().
                registered.RunEx(null, 4, (int)session, user);
            }
            catch
            {
                Dispose();
                throw;
            }
        }

        internal void DisposeAfterExit()
        {
            if (registered != null)
            {
                folder.DeleteTask(name, 0);
                registered = null;
            }
        }

        public void Dispose()
        {
            if (registered != null)
            {
                try { registered.Stop(0); } catch (COMException) { }
                DisposeAfterExit();
            }
        }
    }

    sealed class Host : Form
    {
        enum Phase { Idle, Connecting, WaitingForServer, Running, Stopping }
        readonly string root, python;
        readonly uint parent = (uint)Process.GetCurrentProcess().SessionId;
        readonly int hostPid = Process.GetCurrentProcess().Id;
        readonly System.Windows.Forms.Timer timer = new System.Windows.Forms.Timer();
        readonly Label status = new Label();
        readonly Button run = new Button(), open = new Button(), stop = new Button(), browser = new Button();
        readonly Panel previewPanel = new Panel();
        readonly NotifyIcon tray = new NotifyIcon();
        readonly Stopwatch deadline = new Stopwatch();
        Phase phase = Phase.Idle;
        Preview preview;
        dynamic rdp;
        LaunchTask task;
        uint child;
        int childPid;
        string token, directory;
        bool runAll, closeWhenStopped, hidden;
        Point lastLocation;
        string reason = "";

        internal Host(string root, string python)
        {
            this.root = root; this.python = python;
            Text = "星鐵調度台 · PC 背景執行";
            Size = new Size(1000, 710); MinimumSize = new Size(760, 500);
            StartPosition = FormStartPosition.CenterScreen;
            Font = new Font("Microsoft JhengHei UI", 10);
            var bar = new FlowLayoutPanel { Dock = DockStyle.Top, Height = 53, AutoSize = false, Padding = new Padding(8) };
            run.Text = "一鍵背景執行"; run.AutoSize = true; run.Click += delegate { Start(true); };
            open.Text = "只啟動控制台"; open.AutoSize = true; open.Click += delegate { Start(false); };
            stop.Text = "停止背景模式"; stop.AutoSize = true; stop.Click += delegate { BeginStop("使用者要求停止"); };
            browser.Text = "開啟控制台"; browser.AutoSize = true; browser.Click += delegate { OpenConsole(); };
            var hide = new Button { Text = "背景收起預覽", AutoSize = true };
            hide.Click += delegate { HidePreview(); };
            bar.Controls.AddRange(new Control[] { run, open, stop, browser, hide });
            status.Dock = DockStyle.Top; status.Height = 48; status.Padding = new Padding(12, 8, 8, 4);
            previewPanel.Dock = DockStyle.Fill; previewPanel.BackColor = Color.FromArgb(33, 38, 47);
            Controls.Add(previewPanel); Controls.Add(status); Controls.Add(bar);
            tray.Icon = SystemIcons.Application; tray.Text = "HSR-Auto 背景執行"; tray.Visible = true;
            tray.DoubleClick += delegate { RestorePreview(); };
            var menu = new ContextMenuStrip();
            menu.Items.Add("顯示預覽", null, delegate { RestorePreview(); });
            menu.Items.Add("停止背景模式", null, delegate { BeginStop("使用者要求停止"); });
            tray.ContextMenuStrip = menu;
            timer.Interval = 500; timer.Tick += delegate { Tick(); };
            FormClosing += ClosingHost;
            Resize += delegate { if (WindowState == FormWindowState.Minimized && phase != Phase.Idle) HidePreview(); };
            UpdateUi("準備就緒。請先關閉其他桌面的遊戲及調度台。");
        }

        void UpdateUi(string text)
        {
            status.Text = text;
            run.Enabled = open.Enabled = phase == Phase.Idle;
            stop.Enabled = phase != Phase.Idle && phase != Phase.Stopping;
            browser.Enabled = phase == Phase.Running;
        }

        void HidePreview()
        {
            if (hidden) return;
            lastLocation = RestoreBounds.Location;
            hidden = true;
            WindowState = FormWindowState.Normal;
            // Do not minimize or hide the ActiveX control (can suppress rendering).
            Rectangle area = SystemInformation.VirtualScreen;
            Location = new Point(area.Right + 40, area.Top);
        }

        void RestorePreview()
        {
            if (hidden) { Location = lastLocation; hidden = false; }
            WindowState = FormWindowState.Normal;
            Activate();
        }

        void OpenConsole()
        {
            if (phase != Phase.Running) return;
            try { Process.Start(new ProcessStartInfo("http://127.0.0.1:8720/") { UseShellExecute = true }); }
            catch (Exception ex) { UpdateUi("控制台已啟動，請自行開 http://127.0.0.1:8720/（" + ex.Message + "）"); }
        }

        void Start(bool all)
        {
            if (phase != Phase.Idle) return;
            try
            {
                if (!Native.LocalParent(parent) || !Native.HostIsParentUser(parent)) throw new InvalidOperationException("請由本機主桌面的同一 Windows 帳戶啟動，不可使用其他帳戶提權");
                if (!Protocol.PortFree()) throw new InvalidOperationException("已有調度台使用 8720，請先正常關閉");
                foreach (string name in new [] { "StarRail", "m7a", "March7th Launcher", "March7th Assistant" })
                    foreach (Process p in Process.GetProcessesByName(name))
                        using (p) { if (p.SessionId == parent) throw new InvalidOperationException("請先正常關閉主桌面的星鐵或三月七"); }

                bool enabled;
                if (!Native.WTSIsChildSessionsEnabled(out enabled))
                    throw new Win32Exception(Marshal.GetLastWin32Error(), "無法查詢 Windows 子會話支援");
                if (!enabled)
                {
                    if (MessageBox.Show(this, "第一次需要由 Windows 啟用本機子會話功能。這不會開啟一般遠端登入或降低認證政策。是否啟用？",
                            "啟用本機子會話", MessageBoxButtons.YesNo, MessageBoxIcon.Question) != DialogResult.Yes) return;
                    if (!Native.WTSEnableChildSessions(true))
                        throw new Win32Exception(Marshal.GetLastWin32Error(), "Windows 無法啟用子會話");
                }

                uint existing = Native.Child();
                if (existing != UInt32.MaxValue && existing != 0)
                {
                    if (Native.Active(existing)) throw new InvalidOperationException("已有連線中的子會話，請先正常停止原有主機");
                    if (MessageBox.Show(this, "已存在中斷的子會話。要重新連線至同一 Windows 帳戶的子會話嗎？不會登出或關閉其中其他程式。",
                        "重新連線", MessageBoxButtons.YesNo, MessageBoxIcon.Question) != DialogResult.Yes) return;
                }
                runAll = all;
                token = Guid.NewGuid().ToString("N");
                directory = Path.Combine(root, "userdata", "pc-background");
                Directory.CreateDirectory(directory);
                child = 0; childPid = 0; reason = "";
                phase = Phase.Connecting; deadline.Restart();
                UpdateUi("正在建立本機子會話。若 Windows 顯示登入視窗，請自行確認。");
                preview = new Preview();
                ((ISupportInitialize)preview).BeginInit();
                preview.Dock = DockStyle.Fill; previewPanel.Controls.Add(preview);
                ((ISupportInitialize)preview).EndInit();
                preview.CreateControl();
                object control = preview.ControlObject;
                Preview.Configure(control);
                rdp = control;
                rdp.Connect();
                timer.Start();
            }
            catch (Exception ex) { BeginStop("無法開啟背景模式：" + ex.Message); }
        }

        string FileName(string suffix) { return Path.Combine(directory, token + "." + suffix); }
        void WriteLease(string state)
        {
            string path = FileName("lease"), temporary = FileName("lease.tmp");
            File.WriteAllText(temporary, Protocol.Lease(token, hostPid, parent, child, Native.GetTickCount64(), state), Encoding.ASCII);
            try
            {
                // Python may be reading the previous lease for a few milliseconds.
                for (int attempt = 0; ; attempt++)
                {
                    try
                    {
                        if (File.Exists(path)) File.Replace(temporary, path, null);
                        else File.Move(temporary, path);
                        break;
                    }
                    catch (IOException) { if (attempt >= 2) throw; Thread.Sleep(25); }
                }
            }
            finally { if (File.Exists(temporary)) File.Delete(temporary); }
        }

        bool ConnectionVerified()
        {
            return Native.LocalParent(parent) && Protocol.Target(parent, child, Native.Child()) &&
                Native.Active(child) && Native.SameAccount(parent, child) && rdp != null &&
                Convert.ToInt32(rdp.Connected) == 1;
        }

        bool ReadStatus(string suffix, out int pid, out string outcome)
        {
            pid = 0; outcome = "";
            string path = FileName(suffix);
            if (!File.Exists(path)) return false;
            var info = new FileInfo(path);
            if (info.Length > 255) throw new InvalidOperationException("背景工作狀態格式錯誤");
            if (!Protocol.ReadStatus(File.ReadAllText(path, Encoding.ASCII), token, child, out pid, out outcome))
                throw new InvalidOperationException("背景工作狀態識別不符");
            return true;
        }

        void Tick()
        {
            try
            {
                if (phase == Phase.Connecting)
                {
                    if (deadline.Elapsed.TotalSeconds > 120) throw new TimeoutException("子會話連線逾時，請檢查 Windows 版本及登入");
                    if (!Native.LocalParent(parent)) throw new InvalidOperationException("主桌面已切換");
                    if (Convert.ToInt32(rdp.Connected) != 1) return;
                    uint id = Native.Child();
                    if (!Protocol.Target(parent, id, id) || !Native.Active(id) || !Native.SameAccount(parent, id)) return;
                    child = id;
                    if (!Protocol.PortFree()) throw new InvalidOperationException("控制台埠已有其他程序使用");
                    WriteLease("hold");
                    task = new LaunchTask(root, python, child, token);
                    phase = Phase.WaitingForServer; deadline.Restart();
                    UpdateUi("子會話已連線，正在啟動 HSR-Auto 並核對工作會話…");
                    return;
                }
                if (phase == Phase.WaitingForServer)
                {
                    if (!ConnectionVerified() || deadline.Elapsed.TotalSeconds > 90)
                        throw new InvalidOperationException("子會話或調度台確認失敗");
                    WriteLease("hold");
                    int pid; string outcome;
                    if (ReadStatus("done", out pid, out outcome)) throw new InvalidOperationException("子會話調度台提前停止");
                    if (!ReadStatus("ready", out pid, out outcome)) return;
                    if (outcome != "") throw new InvalidOperationException("背景啟動回報格式錯誤");
                    using (Process process = Process.GetProcessById(pid))
                        if (process.SessionId != child) throw new InvalidOperationException("調度台不在指定子會話");
                    childPid = pid;
                    WriteLease(runAll ? "run" : "open");
                    phase = Phase.Running; deadline.Restart();
                    UpdateUi(runAll ? "背景執行已授權；請在調度台查看工作進度。" : "子會話控制台已啟動，尚未自動開跑。");
                    OpenConsole();
                    return;
                }
                if (phase == Phase.Running)
                {
                    if (!ConnectionVerified() || deadline.Elapsed.TotalHours >= 12)
                        throw new InvalidOperationException("子會話失聯或已達 12 小時上限");
                    using (Process process = Process.GetProcessById(childPid))
                        if (process.HasExited || process.SessionId != child) throw new InvalidOperationException("調度台已離開");
                    int pid; string outcome;
                    if (ReadStatus("done", out pid, out outcome))
                        throw new InvalidOperationException("背景調度台已停止：" + outcome);
                    WriteLease(runAll ? "run" : "open");
                    return;
                }
                if (phase == Phase.Stopping)
                {
                    if (child != 0 && task != null)
                    {
                        try { WriteLease("stop"); } catch (IOException) { }
                        int pid; string outcome;
                        if (ReadStatus("done", out pid, out outcome) && childPid != 0 &&
                            pid == childPid && outcome == "stopped")
                        {
                            task.DisposeAfterExit(); task = null;
                            FinishStop(reason + "（調度台已回報停止）");
                        }
                        else if (deadline.Elapsed.TotalSeconds >= 30)
                            FinishStop(reason + "（逾時，已要求停止本次啟動工作；請核對助手）");
                    }
                    else FinishStop(reason);
                }
            }
            catch (Exception ex)
            {
                if (phase == Phase.Stopping) FinishStop(reason + "；停止確認失敗：" + ex.Message);
                else BeginStop("背景執行停止：" + ex.Message);
            }
        }

        void BeginStop(string message)
        {
            if (phase == Phase.Idle)
            {
                UpdateUi(message); return;
            }
            if (phase == Phase.Stopping) return;
            reason = message;
            phase = Phase.Stopping; deadline.Restart();
            UpdateUi(message + "，正在停止本次背景工作…");
            try { if (child != 0 && task != null) WriteLease("stop"); } catch (IOException) { }
            timer.Start();
        }

        void FinishStop(string message)
        {
            timer.Stop();
            try { if (task != null) task.Dispose(); } catch (Exception) { message += "；請核對排程器中的本次工作"; }
            task = null;
            // Disconnect only the control we own; never log off a session or
            // kill a game or assistant belonging to the user.
            try { if (rdp != null && Convert.ToInt32(rdp.Connected) != 0) rdp.Disconnect(); } catch (Exception) { }
            if (preview != null) { previewPanel.Controls.Remove(preview); preview.Dispose(); preview = null; }
            rdp = null;
            if (child != 0 && token != null)
                foreach (string suffix in new [] {"lease", "lease.tmp", "ready", "ready.tmp", "done", "done.tmp"})
                    try { File.Delete(FileName(suffix)); } catch (IOException) { }
            phase = Phase.Idle; child = 0; childPid = 0;
            RestorePreview(); UpdateUi(message);
            if (closeWhenStopped) Close();
        }

        void ClosingHost(object sender, FormClosingEventArgs args)
        {
            if (phase != Phase.Idle)
            {
                args.Cancel = true;
                closeWhenStopped = true;
                BeginStop("正在關閉背景主機");
            }
            else { tray.Visible = false; tray.Dispose(); timer.Dispose(); }
        }
    }

    static class Program
    {
        [STAThread]
        static int Main(string[] args)
        {
            if (args.Length == 1 && args[0] == "--self-test") return Protocol.SelfTest();
            if (args.Length == 1 && args[0] == "--probe") return Preview.Probe();
            Application.EnableVisualStyles();
            Application.SetCompatibleTextRenderingDefault(false);
            if (args.Length != 2 || !File.Exists(args[0]) || !File.Exists(Path.Combine(args[1], "app", "server.py")))
            {
                MessageBox.Show("請從 HSR-Auto 的 PC-Background.cmd 啟動。", "星鐵調度台"); return 2;
            }
            var user = new WindowsPrincipal(WindowsIdentity.GetCurrent());
            if (!user.IsInRole(WindowsBuiltInRole.Administrator))
            {
                MessageBox.Show("需要由 Windows 權限提示核准啟動背景主機。", "星鐵調度台"); return 2;
            }
            bool first;
            using (var single = new Mutex(true, @"Local\HSRAuto.Background.Host", out first))
            {
                if (!first) { MessageBox.Show("背景主機已啟動，請使用原來的視窗。"); return 2; }
                try { Application.Run(new Host(Path.GetFullPath(args[1]), Path.GetFullPath(args[0]))); }
                finally { single.ReleaseMutex(); }
            }
            return 0;
        }
    }
}
