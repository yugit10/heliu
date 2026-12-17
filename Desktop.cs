using System;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.Threading;
using System.Threading.Tasks;
using System.Windows.Forms;
using System.Runtime.InteropServices;
using Microsoft.Web.WebView2.Core;
[assembly: System.Reflection.AssemblyProduct("合流")]
[assembly: System.Reflection.AssemblyTitle("合流 · 多智能体协作台")]
[assembly: System.Reflection.AssemblyVersion("2.1.0.0")]

sealed class Desktop : Form {
    readonly string root = AppDomain.CurrentDomain.BaseDirectory;
    CoreWebView2Controller controller;
    CoreWebView2 web;
    bool wasMinimized, needsPaint, displayError;
    int paintTicket;
    [DllImport("user32.dll")] static extern bool IsIconic(IntPtr handle);
    readonly Label splash = new Label();
    readonly NotifyIcon tray=new NotifyIcon();
    string LayoutPath {get{return Path.Combine(root,@"..\.local\window.txt");}}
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
        try{
            var a=Array.ConvertAll(File.ReadAllText(LayoutPath).Split(','),Int32.Parse);
            var rect=new Rectangle(a[0],a[1],a[2],a[3]);
            var desktop=Screen.FromRectangle(rect).WorkingArea;
            if(rect.Width>=760 && rect.Height>=540 && desktop.Contains(rect)){
                StartPosition=FormStartPosition.Manual;
                Bounds=rect;
            }
            if(a.Length>4 && a[4]==1)WindowState=FormWindowState.Maximized;
        }catch(Exception){}
        tray.Icon=Icon;
        tray.BalloonTipClicked+=(s,e)=>{if(IsIconic(Handle))WindowState=FormWindowState.Normal;Activate();};
        tray.BalloonTipClosed+=(s,e)=>tray.Visible=false;
        BackColor=Color.White;
        splash.Text="正在启动合流…";
        splash.Font=new Font("Microsoft YaHei UI",12);
        splash.TextAlign=ContentAlignment.MiddleCenter;
        splash.Dock=DockStyle.Fill;
        Controls.Add(splash);
        Activated+=(s,e)=>ScheduleDisplay();
        LocationChanged+=(s,e)=>ScheduleDisplay();
        splash.Click+=(s,e)=>{
            if(displayError && web!=null && !exiting){
                try{web.Reload();}catch(COMException){splash.Text="显示进程已退出，请重新启动合流。";}
            }
        };
        Shown+=Launch;
    }
    // WM_SIZE carries the transition even if WinForms keeps the old client dimensions.
    protected override void WndProc(ref Message m) {
        const int WM_SIZE=5, SIZE_MINIMIZED=1;
        base.WndProc(ref m);
        if(m.Msg!=WM_SIZE || exiting || IsDisposed)return;
        if(m.WParam.ToInt32()==SIZE_MINIMIZED){
            wasMinimized=true;
            paintTicket++;
            if(controller!=null)try{controller.IsVisible=false;}catch(COMException){}
        }else{
            if(wasMinimized)needsPaint=true;
            wasMinimized=false;
            PlaceView(false);
            ScheduleDisplay();
        }
    }
    async void ScheduleDisplay(){
        if(exiting || controller==null || !IsHandleCreated || IsDisposed)return;
        int ticket=++paintTicket;
        await Task.Delay(90);
        if(ticket!=paintTicket || exiting || IsDisposed || !IsHandleCreated || IsIconic(Handle))return;
        // The compositor may still have a hidden surface after a same-size restore.
        PlaceView(needsPaint || wasMinimized);
        wasMinimized=false;
        needsPaint=false;
    }
    void PlaceView(bool repaint){
        if(exiting || controller==null || displayError || !IsHandleCreated || IsIconic(Handle))return;
        var bounds=ClientRectangle;
        if(bounds.Width<2 || bounds.Height<2)return;
        try{
            if(repaint){
                controller.IsVisible=false;
                controller.Bounds=new Rectangle(0,0,bounds.Width-1,bounds.Height);
            }
            controller.Bounds=bounds;
            controller.NotifyParentWindowPositionChanged();
            controller.IsVisible=true;
        }catch(COMException){ShowError("窗口绘制失败，请点击此处恢复页面。");}
    }
    void ShowError(string message){
        if(exiting || IsDisposed)return;
        displayError=true;
        if(controller!=null)try{controller.IsVisible=false;}catch(COMException){}
        splash.Text=message;
        splash.Cursor=Cursors.Hand;
        splash.Show();
        splash.BringToFront();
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
            if(exiting || IsDisposed)return;
            controller=await env.CreateCoreWebView2ControllerAsync(Handle);
            if(exiting || IsDisposed){controller.Close();return;}
            web=controller.CoreWebView2;
            controller.IsVisible=false;
            controller.Bounds=ClientRectangle;
            web.Settings.AreDevToolsEnabled=false;
            web.Settings.IsStatusBarEnabled=false;
            var cm=web.CookieManager;
            var cookie=cm.CreateCookie("heliu",token,"127.0.0.1","/");
            cookie.IsHttpOnly=true;
            cookie.SameSite=CoreWebView2CookieSameSiteKind.Strict;
            cm.AddOrUpdateCookie(cookie);
            web.WebMessageReceived+=(s,e)=>{
                if(!exiting && e.Source.StartsWith(origin+"/",StringComparison.Ordinal) && e.WebMessageAsJson=="\"folder\""){
                    BeginInvoke(new Action(()=>{
                        if(exiting || web==null)return;
                        using(var pick=new FolderBrowserDialog()){
                            pick.Description="选择工程文件夹。只有勾选的文本会参与任务。";
                            pick.ShowNewFolderButton=false;
                            if(pick.ShowDialog(this)==DialogResult.OK && web!=null)
                                web.PostWebMessageAsString(pick.SelectedPath);
                        }
                    }));
                    return;
                }
                if(!exiting && ActiveForm!=this && e.Source.StartsWith(origin+"/",StringComparison.Ordinal) && e.WebMessageAsJson=="\"finished\""){
                    tray.Visible=true;
                    tray.ShowBalloonTip(6000,"合流","任务已完成或需要处理，点击查看。",ToolTipIcon.Info);
                }
            };
            web.NavigationStarting+=(s,e)=>{e.Cancel=!e.Uri.StartsWith(origin+"/",StringComparison.Ordinal);};
            web.NewWindowRequested+=(s,e)=>{e.Handled=true;};
            web.ProcessFailed+=(s,e)=>{
                if(e.ProcessFailedKind==CoreWebView2ProcessFailedKind.RenderProcessExited)
                    ShowError("页面进程已停止。点击此处恢复页面，未保存的输入可能丢失。");
                if(e.ProcessFailedKind==CoreWebView2ProcessFailedKind.BrowserProcessExited)
                    ShowError("显示服务已停止，请重新启动合流。");
            };
            web.NavigationCompleted+=(s,e)=>{
                if(exiting || IsDisposed)return;
                if(!e.IsSuccess){ShowError("工作台加载失败，点击此处重试。");return;}
                displayError=false;
                splash.Hide();
                PlaceView(false);
                ScheduleDisplay();
                if(!IsIconic(Handle) && ActiveForm==this)
                    controller.MoveFocus(CoreWebView2MoveFocusReason.Programmatic);
            };
            web.Navigate(origin+"/");
        } catch(Exception err) {
            if(!exiting){ MessageBox.Show("无法启动合流。\n"+err.Message,Text); Close(); }
        }
    }
    protected override async void OnFormClosing(FormClosingEventArgs e) {
        if(!exiting && web!=null && e.CloseReason==CloseReason.UserClosing){
            e.Cancel=true;
            if(!Enabled)return;
            Enabled=false;
            try{
                await web.ExecuteScriptAsync("if(typeof flushDraft==='function')flushDraft()");
                for(int i=0;i<25 && await web.ExecuteScriptAsync("typeof window.draftsSaved==='undefined' || window.draftsSaved")=="false";i++)await System.Threading.Tasks.Task.Delay(40);
                var active=await web.ExecuteScriptAsync("runs.some(r=>r.status==='running'||r.status==='waiting')");
                if(active=="true" && MessageBox.Show("还有进行中的任务。关闭会停止执行，已完成的步骤会保留。确定关闭？",Text,MessageBoxButtons.YesNo)!=DialogResult.Yes){Enabled=true;return;}
            }catch(Exception){}
            exiting=true;
            BeginInvoke(new Action(Close));
            return;
        }
        exiting=true;
        tray.Dispose();
        try{
            var r=WindowState==FormWindowState.Normal?Bounds:RestoreBounds;
            File.WriteAllText(LayoutPath,String.Join(",",r.X,r.Y,r.Width,r.Height,WindowState==FormWindowState.Maximized?1:0));
        }catch(Exception){}
        if(controller!=null){
            try{controller.Close();}catch(COMException){}
            controller=null;
            web=null;
        }
        if(server!=null){
            try {server.StandardInput.Close();server.WaitForExit(5500);}catch(Exception){}
            server.Dispose();
        }
        base.OnFormClosing(e);
    }
}
