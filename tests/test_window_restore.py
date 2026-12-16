"""Opt-in native WebView2 integration test. Run after build with HELIU_TEST_WINDOW=1."""
import os
import tempfile
import unittest
import shutil
import subprocess
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]

CHECK=r"""
    async void CheckRestore(object sender,EventArgs e){
        try{
            string ready="false";
            for(int i=0;i<100 && ready!="true";i++){
                await Task.Delay(150);
                if(web!=null)ready=await web.ExecuteScriptAsync("!!document.querySelector('#nodes .node')");
            }
            if(ready!="true")throw new Exception("startup");
            await web.ExecuteScriptAsync("document.querySelector('#goal').value='window-test-draft'");
            int count=0;
            foreach(int delay in new int[]{150,400,1500,80,600,3000,250,800}){
                WindowState=FormWindowState.Minimized;
                await Task.Delay(delay);
                WindowState=FormWindowState.Normal;
                await Task.Delay(480);
                if(!controller.IsVisible || controller.Bounds!=ClientRectangle)
                    throw new Exception("native surface hidden or out of bounds");
                var draft=await web.ExecuteScriptAsync("document.querySelector('#goal').value==='window-test-draft' && document.visibilityState==='visible' && innerWidth>300");
                if(draft!="true")throw new Exception("lost draft or document hidden");
                using(var buffer=new MemoryStream()){
                    await web.CapturePreviewAsync(CoreWebView2CapturePreviewImageFormat.Png,buffer);
                    buffer.Position=0;
                    using(var bitmap=new Bitmap(buffer)){
                        int dark=0;
                        for(int y=0;y<bitmap.Height;y+=8)
                          for(int x=0;x<bitmap.Width;x+=8)
                            if(bitmap.GetPixel(x,y).R<180)dark++;
                        if(dark<30)throw new Exception("empty frame");
                    }
                }
                count++;
            }
            File.WriteAllText(Path.Combine(root,"check.txt"),"passed "+count);
        }catch(Exception ex){
            File.WriteAllText(Path.Combine(root,"check.txt"),ex.ToString());
        }
        Close();
    }
"""


@unittest.skipUnless(os.name=="nt" and os.environ.get("HELIU_TEST_WINDOW")=="1","opt-in Windows test")
class RestoreTest(unittest.TestCase):
    def test_restore_and_draft(self):
        with tempfile.TemporaryDirectory(dir=ROOT/".local",ignore_cleanup_errors=True) as folder:
            tmp=Path(folder)
            dest=tmp/"test"
            dest.mkdir()
            for name in ("Microsoft.Web.WebView2.Core.dll","WebView2Loader.dll"):
                shutil.copy(ROOT/"desktop-app"/name,dest/name)
            code=(ROOT/"Desktop.cs").read_text("utf8")
            code=code.replace('Local\\Heliu.Desktop.01','Local\\Heliu.NativeCheck')
            code=code.replace('合流 · 多智能体协作台','合流 · 离线窗口自检')
            code=code.replace('Shown+=Launch;','Shown+=Launch; Shown+=CheckRestore;')
            code=code.replace('async void Launch(',CHECK+'\n    async void Launch(')
            code=code.replace('Path.Combine(root,@"runtime\\python.exe")',
                '@"'+str(ROOT/"desktop-app"/"runtime"/"python.exe").replace('"','""')+'"')
            long_test=os.environ.get("HELIU_LONG_RESTORE")=="1"
            if long_test:
                code=code.replace("3000,250,800","3000,250,800,75000")
            (tmp/"check.cs").write_text(code,"utf8")
            (tmp/"app.py").write_text("""
import sys,time
sys.path.insert(0,"""+repr(str(ROOT))+""")
import app,providers,quotas
from pathlib import Path
providers.catalog=lambda:{k:dict(name=k,ready=True,note="offline") for k in ("codex","deepseek","agy","claude")}
providers.google_info=lambda:{}
quotas.Quotas.read=lambda self,name:dict(error="offline",checked=time.time())
create=app.create_app
app.create_app=lambda:create(Path("temp.db"),lambda *_:"test")
app.desktop()
""","utf8")
            compiler=Path(os.environ["windir"])/"Microsoft.NET"/"Framework64"/"v4.0.30319"/"csc.exe"
            subprocess.run([compiler,"/nologo","/target:winexe","/platform:x64","/codepage:65001",
                "/out:test/check.exe","/reference:test/Microsoft.Web.WebView2.Core.dll","check.cs"],check=True,cwd=tmp)
            subprocess.run([dest/"check.exe"],cwd=tmp,check=True,timeout=150 if long_test else 60)
            self.assertEqual((dest/"check.txt").read_text("utf8"),"passed 9" if long_test else "passed 8")


if __name__=="__main__":
    unittest.main()
