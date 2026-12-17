// One ephemeral Windows AppContainer per command. No network capabilities.
using System;
using System.ComponentModel;
using System.IO;
using System.Text;
using System.Runtime.InteropServices;
using System.Security.AccessControl;
using System.Security.Principal;
using P = System.IntPtr;

class Runner {
    [StructLayout(LayoutKind.Sequential)]
    struct Security { public P sid, caps; public int count, reserved; }
    [StructLayout(LayoutKind.Sequential)]
    struct Startup {
        public int size;
        public P reserved,desktop,title;
        public int x,y,w,h,xcount,ycount,fill,flags;
        public short show,reserved2;
        public P bytes,input,output,error,attrs;
    }
    [StructLayout(LayoutKind.Sequential)]
    struct ProcessInfo { public P process,thread; public int pid,tid; }
    [StructLayout(LayoutKind.Sequential)]
    struct Limits {
        public long processTime,jobTime;
        public int flags;
        public P min,max;
        public int processes;
        public P affinity;
        public int priority,schedule;
        public ulong a,b,c,d,e,f;
        public P processMemory,jobMemory,peakProcess,peakJob;
    }
    [DllImport("userenv.dll",CharSet=CharSet.Unicode)]
    static extern int CreateAppContainerProfile(string n,string d,string desc,P caps,int count,out P sid);
    [DllImport("userenv.dll",CharSet=CharSet.Unicode)]
    static extern int DeleteAppContainerProfile(string name);
    [DllImport("advapi32.dll")] static extern P FreeSid(P sid);
    [DllImport("kernel32.dll",SetLastError=true)] static extern bool InitializeProcThreadAttributeList(P list,int count,int flags,ref P size);
    [DllImport("kernel32.dll",SetLastError=true)] static extern bool UpdateProcThreadAttribute(P list,int flags,P key,ref Security security,P size,P last,P previous);
    [DllImport("kernel32.dll",CharSet=CharSet.Unicode,SetLastError=true)]
    static extern bool CreateProcess(string exe,StringBuilder cmd,P pa,P ta,bool inherit,int flags,P env,string cwd,ref Startup info,out ProcessInfo process);
    [DllImport("kernel32.dll",SetLastError=true)] static extern P CreateJobObject(P attr,string name);
    [DllImport("kernel32.dll",SetLastError=true)] static extern bool SetInformationJobObject(P job,int type,ref Limits limits,int size);
    [DllImport("kernel32.dll",SetLastError=true)] static extern bool AssignProcessToJobObject(P job,P proc);
    [DllImport("kernel32.dll",SetLastError=true)] static extern uint ResumeThread(P thread);
    [DllImport("kernel32.dll")] static extern uint WaitForSingleObject(P handle,int ms);
    [DllImport("kernel32.dll")] static extern bool GetExitCodeProcess(P proc,out int code);
    [DllImport("kernel32.dll")] static extern bool TerminateProcess(P proc,uint status);
    [DllImport("kernel32.dll")] static extern bool CloseHandle(P handle);
    [DllImport("kernel32.dll",SetLastError=true)] static extern bool SetHandleInformation(P h,int mask,int flags);

    static void Check(bool ok) { if(!ok) throw new Win32Exception(Marshal.GetLastWin32Error()); }
    static void Grant(string path,SecurityIdentifier who,FileSystemRights rights) {
        var acl=Directory.GetAccessControl(path);
        acl.AddAccessRule(new FileSystemAccessRule(who,rights,InheritanceFlags.ObjectInherit|InheritanceFlags.ContainerInherit,PropagationFlags.None,AccessControlType.Allow));
        Directory.SetAccessControl(path,acl);
    }
    static int Run(string root,string tool,string command,P sid) {
        var who=new SecurityIdentifier(sid);
        string cwd=Path.Combine(root,"work"),bin=Path.Combine(root,"bin");
        Grant(root,who,FileSystemRights.ReadAndExecute);
        Grant(cwd,who,FileSystemRights.Modify);
        var si=new Startup {size=Marshal.SizeOf(typeof(Startup)),flags=0x100};
        P size=P.Zero;
        InitializeProcThreadAttributeList(P.Zero,1,0,ref size);
        si.attrs=Marshal.AllocHGlobal(size);
        Check(InitializeProcThreadAttributeList(si.attrs,1,0,ref size));
        var sec=new Security{sid=sid};
        Check(UpdateProcThreadAttribute(si.attrs,0,(P)0x20009,ref sec,(P)Marshal.SizeOf(sec),P.Zero,P.Zero));
        var limits=new Limits {flags=0x2000|0x8|0x200,processes=16,jobMemory=(P)(768*1024*1024)};
        P job=CreateJobObject(P.Zero,null);
        Check(job!=P.Zero && SetInformationJobObject(job,9,ref limits,Marshal.SizeOf(limits)));
        using(var log=new FileStream(Path.Combine(root,"log"),FileMode.CreateNew,FileAccess.Write,FileShare.Read))
        using(var input=new FileStream(Path.Combine(root,"empty"),FileMode.CreateNew,FileAccess.ReadWrite,FileShare.Read)){
            si.output=si.error=log.SafeFileHandle.DangerousGetHandle();
            si.input=input.SafeFileHandle.DangerousGetHandle();
            Check(SetHandleInformation(si.input,1,1) && SetHandleInformation(si.output,1,1));
            ProcessInfo pi;
            var exe=Path.Combine(bin,tool+".exe");
            var environment=new string[]{"USERPROFILE","LOCALAPPDATA","APPDATA"};
            var previous=Array.ConvertAll(environment,x=>Environment.GetEnvironmentVariable(x));
            try {
                foreach(var key in environment) Environment.SetEnvironmentVariable(key,cwd);
                Check(CreateProcess(exe,new StringBuilder("\""+exe+"\" "+command),P.Zero,P.Zero,true,0x08080004,P.Zero,cwd,ref si,out pi));
            } finally {
                for(int i=0;i<environment.Length;i++) Environment.SetEnvironmentVariable(environment[i],previous[i]);
            }
            try {
                Check(AssignProcessToJobObject(job,pi.process));
                Check(ResumeThread(pi.thread)!=0xffffffff);
                int code;
                for(int i=0;i<450;i++){
                    if(WaitForSingleObject(pi.process,100)==0){
                        Check(GetExitCodeProcess(pi.process,out code));
                        Console.WriteLine(code);return 0;
                    }
                    if(log.Length>1048576) throw new Exception("output limit");
                }
                throw new Exception("timeout");
            } finally {
                TerminateProcess(pi.process,1);
                CloseHandle(job);CloseHandle(pi.process);CloseHandle(pi.thread);
            }
        }
    }
    static int Main(string[] args) {
        if(args.Length!=3 || (args[1]!="python" && args[1]!="node"))return 2;
        var name="Heliu.Run."+Guid.NewGuid().ToString("N");
        try {
            P sid;
            Marshal.ThrowExceptionForHR(CreateAppContainerProfile(name,name,name,P.Zero,0,out sid));
            try {return Run(args[0],args[1],args[2],sid);}
            finally {FreeSid(sid);DeleteAppContainerProfile(name);}
        } catch(Exception e) {
            Console.Error.WriteLine(e.Message);return 1;
        }
    }
}
