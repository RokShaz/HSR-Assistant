using System;
using System.IO;
using System.Text;
using System.Text.Json;
using System.Windows.Forms;
using Microsoft.Web.WebView2.WinForms;
using Microsoft.Web.WebView2.Core;

internal class Lab : Form
{
    const string Site = "https://act.hoyolab.com/app/community-game-records-sea/rpg/";
    readonly WebView2 browser = new() { Dock=DockStyle.Fill };
    readonly Button read = new() { Text="核對區服與 UID 後，讀取繁中戰績", Dock=DockStyle.Top, Height=44, Enabled=false };

    [STAThread]
    static void Main(string[] args)
    {
        ApplicationConfiguration.Initialize();
        int slot = args.Length == 1 ? int.Parse(args[0]) : 1;
        if (slot is >= 1 and <= 5) Application.Run(new Lab(slot));
    }

    Lab(int slot)
    {
        Width=1150; Height=850; Text="星鐵調度台 · HoYoLAB";
        Controls.Add(browser); Controls.Add(read);
        Shown += async (_,_) => {
            try {
                var dir=Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),"HSR-Assistant",slot == 1 ? "Lab" : $"Lab-{slot}");
                var env=await CoreWebView2Environment.CreateAsync(null,dir);
                await browser.EnsureCoreWebView2Async(env);
                var core=browser.CoreWebView2;
                core.Settings.IsWebMessageEnabled=false;
                core.Settings.AreHostObjectsAllowed=false;
                core.Settings.IsPasswordAutosaveEnabled=false;
                core.Settings.IsGeneralAutofillEnabled=false;
                core.NewWindowRequested+=(_,e)=>e.Handled=true;
                core.PermissionRequested+=(_,e)=>e.State=CoreWebView2PermissionState.Deny;
                core.NavigationStarting+=(_,e)=>{
                    if (!Uri.TryCreate(e.Uri,UriKind.Absolute,out var url) || url.Scheme!="https" ||
                        !url.IsDefaultPort || !(url.Host.EndsWith(".hoyolab.com") || url.Host.EndsWith(".hoyoverse.com"))) e.Cancel=true;
                    else Text=$"星鐵調度台 · 登入位置 {slot} · {url.Host}";
                };
                core.Navigate(Site+"index.html?gid=6&lang=zh-tw");
                read.Enabled=true;
            } catch { MessageBox.Show("無法開啟官方登入頁。請確認 Microsoft Edge WebView2 Runtime 已安裝。"); Close(); }
        };
        read.Click += async (_,_) => {
            read.Enabled=false;
            try {
                if(!browser.Source.AbsoluteUri.StartsWith(Site,StringComparison.Ordinal)) throw new Exception();
                await browser.ExecuteScriptAsync(File.ReadAllText(Path.Combine(AppContext.BaseDirectory,"bridge","read.js")));
                for(int n=0;n<1200 && !IsDisposed;n++){
                    await System.Threading.Tasks.Task.Delay(600);
                    if(IsDisposed || !browser.Source.AbsoluteUri.StartsWith(Site,StringComparison.Ordinal)) break;
                    using var doc=JsonDocument.Parse(await browser.ExecuteScriptAsync("window.__hsrRead || null"));
                    var state=doc.RootElement;
                    if(state.TryGetProperty("done",out var result)){
                        var bytes=Encoding.UTF8.GetBytes(result.GetRawText());
                        using(var output=Console.OpenStandardOutput()) output.Write(bytes,0,bytes.Length);
                        Close(); return;
                    }
                    if(state.TryGetProperty("error",out var msg)){MessageBox.Show(msg.GetString());return;}
                    if(state.TryGetProperty("progress",out var p)) read.Text=p.GetString()+" · 關閉視窗即可取消";
                }
            } catch { if(!IsDisposed) MessageBox.Show("請回到繁體中文戰績總覽後重試。"); }
            finally { if(!IsDisposed){read.Enabled=true;read.Text="讀取繁中戰績";} }
        };
    }
}
