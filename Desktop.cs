using System;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.Threading;
using System.Threading.Tasks;
using System.Windows.Forms;
using System.Runtime.InteropServices;
using Microsoft.Web.WebView2.Core;
using Microsoft.Web.WebView2.WinForms;
[assembly: System.Reflection.AssemblyProduct("合流")]
[assembly: System.Reflection.AssemblyTitle("合流 · 多智能体协作台")]
[assembly: System.Reflection.AssemblyVersion("1.1.0.0")]

sealed class Desktop : Form {
    readonly string root = AppDomain.CurrentDomain.BaseDirectory;
    readonly WebView2 view = new WebView2();
    readonly Label splash = new Label();
    Process server;
    bool exiting;
    [DllImport("user32.dll")] static extern bool SetProcessDpiAwarenessContext(IntPtr context);

    [STAThread]
    static void Main() {
        using (var mutex = new Mutex(false, @"Local\Heliu.Desktop.01")) {
            bool owner;
            try { owner=mutex.WaitOne(0); } catch(AbandonedMutexException){ owner=true; }
            if(!owner){MessageBox.Show("合流已启动，请从任务栏打开。","合流");return;}
            try {
                SetProcessDpiAwarenessContext(new IntPtr(-4));
                Application.EnableVisualStyles();
                Application.SetCompatibleTextRenderingDefault(false);
                Application.Run(new Desktop());
            } finally {mutex.ReleaseMutex();}
        }
    }
    Desktop() {
        Text="合流 · 多智能体协作台";
        Icon=Icon.ExtractAssociatedIcon(Application.ExecutablePath);
        StartPosition=FormStartPosition.CenterScreen;
        var area=Screen.PrimaryScreen.WorkingArea;
        double scale;
        using(var g=Graphics.FromHwnd(IntPtr.Zero)){scale=g.DpiX/96.0;}
        Size=new Size(Math.Min((int)(1350*scale),area.Width-40),Math.Min((int)(900*scale),area.Height-40));
        MinimumSize=new Size(760,540);
        BackColor=Color.White;
        splash.Text="正在启动合流…";
        splash.Font=new Font("Microsoft YaHei UI",12);
        splash.TextAlign=ContentAlignment.MiddleCenter;
        splash.Dock=DockStyle.Fill;
        view.Dock=DockStyle.Fill;
        Controls.Add(splash);
        Controls.Add(view);
        Resize+=(sender,args)=>{
            if(exiting || view.IsDisposed)return;
            view.Visible=WindowState!=FormWindowState.Minimized;
            if(view.Visible)view.Invalidate(true);
        };
        Shown+=Launch;
    }
    async void Launch(object sender,EventArgs args) {
        try {
            string token=Guid.NewGuid().ToString("N");
            var info=new ProcessStartInfo(Path.Combine(root,@"runtime\python.exe"),"-X utf8 app.py");
            info.UseShellExecute=false;
            info.CreateNoWindow=true;
            info.RedirectStandardInput=true;
            info.RedirectStandardOutput=true;
            info.WorkingDirectory=Path.GetFullPath(Path.Combine(root,".."));
            info.EnvironmentVariables["HELIU_SESSION"]=token;
            server=Process.Start(info);
            var line=server.StandardOutput.ReadLineAsync();
            if(await Task.WhenAny(line,Task.Delay(25000))!=line) throw new Exception("启动本地服务超时。");
            int port;
            if(!int.TryParse(await line,out port))throw new Exception("本地服务未能启动。");
            if(exiting)return;
            var origin="http://127.0.0.1:"+port;
            var env=await CoreWebView2Environment.CreateAsync(null,Path.GetFullPath(Path.Combine(root,@"..\.local\BrowserProfile")));
            await view.EnsureCoreWebView2Async(env);
            if(exiting)return;
            var web=view.CoreWebView2;
            web.Settings.AreDevToolsEnabled=false;
            web.Settings.IsStatusBarEnabled=false;
            var cm=web.CookieManager;
            var cookie=cm.CreateCookie("heliu",token,"127.0.0.1","/");
            cookie.IsHttpOnly=true;
            cookie.SameSite=CoreWebView2CookieSameSiteKind.Strict;
            cm.AddOrUpdateCookie(cookie);
            web.NavigationStarting+=(s,e)=>{e.Cancel=!e.Uri.StartsWith(origin+"/",StringComparison.Ordinal);};
            web.NewWindowRequested+=(s,e)=>{e.Handled=true;};
            web.NavigationCompleted+=(s,e)=>{splash.Hide();view.Focus();};
            web.Navigate(origin+"/");
        } catch(Exception err) {
            if(!exiting){ MessageBox.Show("无法启动合流。\n"+err.Message,Text); Close(); }
        }
    }
    protected override async void OnFormClosing(FormClosingEventArgs e) {
        if(!exiting && view.CoreWebView2!=null && e.CloseReason==CloseReason.UserClosing){
            e.Cancel=true;
            if(!Enabled)return;
            Enabled=false;
            try{
                var active=await view.ExecuteScriptAsync("runs.some(r=>r.status==='running'||r.status==='waiting')");
                if(active=="true" && MessageBox.Show("还有进行中的任务。关闭会停止执行，已完成的步骤会保留。确定关闭？",Text,MessageBoxButtons.YesNo)!=DialogResult.Yes){Enabled=true;return;}
            }catch(Exception){}
            exiting=true;
            BeginInvoke(new Action(Close));
            return;
        }
        exiting=true;
        if(server!=null){
            try {server.StandardInput.Close();server.WaitForExit(5500);}catch(Exception){}
            server.Dispose();
        }
        base.OnFormClosing(e);
    }
}
