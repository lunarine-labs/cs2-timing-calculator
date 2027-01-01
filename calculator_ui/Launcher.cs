using System;
using System.Diagnostics;
using System.IO;
using System.Reflection;
using System.Windows.Forms;

[assembly: AssemblyTitle("CS2 Timing Calculator · 折纸版")]
[assembly: AssemblyProduct("CS2 Timing Calculator · 折纸版")]
[assembly: AssemblyVersion("1.0.2.0")]
[assembly: AssemblyFileVersion("1.0.2.0")]

internal static class Launcher
{
    // Only the Windows wrapper prepares maps. The calculator itself stays offline.
    private static void PrepareMaps(string root, string runtime, bool headless)
    {
        var info = new ProcessStartInfo(runtime, "-I -B -X utf8 -m cs2_timing.setup_maps") {
            WorkingDirectory = root,
            UseShellExecute = false,
            CreateNoWindow = true,
            RedirectStandardError = true,
            StandardErrorEncoding = System.Text.Encoding.UTF8
        };
        using (var p = Process.Start(info)) {
            var report = p.StandardError.ReadToEndAsync();
            if (!headless && !p.WaitForExit(650)) {
                using (var window = new Form()) {
                    window.Text = "CS2 Timing Calculator · 折纸版";
                    window.FormBorderStyle = FormBorderStyle.FixedDialog;
                    window.StartPosition = FormStartPosition.CenterScreen;
                    window.ControlBox = false;
                    window.AutoScaleMode = AutoScaleMode.Dpi;
                    window.Width = 460;
                    window.Height = 138;
                    window.Controls.Add(new Label {
                        AutoSize = true, Left = 20, Top = 18,
                        Text = "正在准备七张地图。首次使用可能需要从 GitHub 下载约 55 MB。"
                    });
                    window.Controls.Add(new ProgressBar {
                        Left = 20, Width = 400, Top = 53, Height = 13, Style = ProgressBarStyle.Marquee
                    });
                    window.Show();
                    while (!p.WaitForExit(70)) Application.DoEvents();
                }
            }
            p.WaitForExit();
            if (p.ExitCode != 0)
                throw new InvalidOperationException("地图准备失败。请检查网络和文件夹写入权限，或按 README.md 离线导入。\n\n" + report.Result);
        }
    }

    [STAThread]
    private static int Main(string[] args)
    {
        bool headless = args.Length == 2 && args[0] == "--no-browser";
        int port;
        string options = "";
        if (headless) {
            if (!int.TryParse(args[1], out port) || port < 1024 || port > 65535) return 2;
            options = " --no-browser --port " + port;
        } else if (args.Length > 0) return 2;

        try {
            string root = AppDomain.CurrentDomain.BaseDirectory;
            string runtime = Path.Combine(root, "runtime", "python.exe");
            string script = Path.Combine(root, "calculator_ui", "server.py");
            if (!File.Exists(runtime) || !File.Exists(script))
                throw new FileNotFoundException("请完整解压后启动。程序需要同一目录下的 runtime 和 calculator_ui。");
            PrepareMaps(root, runtime, headless);
            var info = new ProcessStartInfo(runtime, "-I -B -X utf8 \"" + script + "\"" + options) {
                WorkingDirectory = root,
                UseShellExecute = false,
                CreateNoWindow = true,
                RedirectStandardError = true,
                StandardErrorEncoding = System.Text.Encoding.UTF8
            };
            using (var p = Process.Start(info)) {
                var text = p.StandardError.ReadToEnd();
                p.WaitForExit();
                if (p.ExitCode != 0)
                    throw new InvalidOperationException("启动失败，请检查是否已完整解压。\n" +
                        (text.Length > 420 ? text.Substring(text.Length - 420) : text));
                return 0;
            }
        } catch (Exception e) {
            if (!headless)
                MessageBox.Show(e.Message, "CS2 Timing Calculator · 折纸版", MessageBoxButtons.OK, MessageBoxIcon.Error);
            return 1;
        }
    }
}
