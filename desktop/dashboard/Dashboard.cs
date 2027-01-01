// SPDX-License-Identifier: AGPL-3.0
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Net.Http;
using System.Text;
using System.Threading.Tasks;
using Avalonia;
using Avalonia.Controls;
using Avalonia.Input;
using Avalonia.Interactivity;
using Avalonia.Layout;
using Avalonia.Media;
using Avalonia.Media.Imaging;
using Avalonia.Threading;
using Newtonsoft.Json.Linq;

namespace MFAAvalonia.Desktop;

internal sealed partial class Dashboard
{
    const string Pink = "#C73575", Ink = "#23243B", Muted = "#626B80", Blue = "#537AC2";
    const string Paper = "#FFFFFF", Edge = "#E2E6EF", Wash = "#F6F8FC";
    static readonly FontFamily Font = new("Microsoft JhengHei UI, Microsoft JhengHei, Segoe UI");
    static readonly FontFamily Icons = new("Segoe Fluent Icons, Segoe MDL2 Assets");
    static readonly HttpClient Client = new(new HttpClientHandler {UseProxy=false, AllowAutoRedirect=false})
        {BaseAddress=new Uri("http://127.0.0.1:8720/api/"), Timeout=TimeSpan.FromSeconds(5)};
    readonly Window mainWindow;
    readonly Grid overlay = GridOf("202,*","*");
    readonly StackPanel navigation = Stack(4);
    readonly ScrollViewer content = new();
    readonly TextBox search = new() {PlaceholderText="搜尋任務", MinHeight=36, FontSize=14};
    readonly DispatcherTimer timer = new() {Interval=TimeSpan.FromSeconds(1.5)};
    readonly Bitmap mascot = new(Path.Combine(AppContext.BaseDirectory,"express.png"));

    JObject state = new();
    JObject Job => state["job"] as JObject ?? new JObject();
    JObject Modes => state["settings"]?["modes"] as JObject ?? new JObject();
    bool Running => (string)Job["state"]=="running";
    bool Enabled(string key) => (bool?)Modes[key]==true;
    bool loading, sending, online;
    int generation;
    string page="總覽", stamp="", error="";
    bool compact;

    public static void Register()
    {
        Window.WindowOpenedEvent.AddClassHandler<Window>((w, _) =>
        {
            if (w.GetType().Name=="RootView" && w.Content is Grid host)
                Dispatcher.UIThread.Post(() => new Dashboard(w,host));
        });
    }

    Dashboard(Window w, Grid host)
    {
        mainWindow=w;
        w.MinWidth=880;
        w.MinHeight=590;
        overlay.Background=Brush(Wash);
        overlay.ZIndex=50;
        host.Children.Add(overlay);
        var rail=GridOf("*","Auto,Auto,*,Auto");
        rail.Background=Brush("#EEF2F9");
        var brand=Row(10);
        brand.Children.Add(Box(Text("星",18,Paper,true),Pink,20,0,38,38));
        var identity=Stack(2);
        identity.Children.Add(Text("星鐵調度台",16,Ink,true));
        identity.Children.Add(Text("Windows  ·  v4.9",12,Muted));
        brand.Children.Add(identity);
        brand.Margin=new Thickness(16,24,8,18);
        Add(rail,brand);
        search.Margin=new Thickness(12,0,12,14);
        search.TextChanged+=(_,_)=>{if (search.Text?.Length>0 || page=="任務") Go("任務",false);};
        Add(rail,search,0,1);
        navigation.Margin=new Thickness(10,0);
        Add(rail,new ScrollViewer{Content=navigation},0,2);
        var bottom=Stack(6);
        bottom.Margin=new Thickness(10,8,10,14);
        bottom.Children.Add(Nav("\uE8F1","MFA 工作台",ShowMfa));
        bottom.Children.Add(Nav("\uE77B","HoYoLAB 戰績",()=>Process.Start(new ProcessStartInfo("http://127.0.0.1:8720/#hoyolab"){UseShellExecute=true})));
        bottom.Children.Add(Nav("\uE713","詳細設定",OpenSettings));
        Add(rail,bottom,0,3);
        Add(overlay,rail);
        Add(overlay,content,1);
        var back=Button("返回總覽",()=>{overlay.IsVisible=true;Go("總覽");},true,"\uE72B");
        back.HorizontalAlignment=HorizontalAlignment.Right;
        back.VerticalAlignment=VerticalAlignment.Bottom;
        back.Margin=new Thickness(12);
        back.ZIndex=49;
        host.Children.Add(back);
        w.KeyDown+=(_,e)=>{
            if (e.Key==Key.K && e.KeyModifiers==KeyModifiers.Control) {
                overlay.IsVisible=true; search.Focus(); search.SelectAll(); e.Handled=true;
            }
        };
        compact=w.Bounds.Width<1100;
        w.SizeChanged+=(_,e)=>{bool small=e.NewSize.Width<1100;if(compact!=small){compact=small;Render();}};
        timer.Tick+=async (_,_)=>await Refresh();
        w.Closed+=(_,_)=>timer.Stop();
        Navigate();
        content.Content=Text("正在連線至本機調度服務…",16,Muted);
        timer.Start();
        _=Refresh();
    }

    void ShowMfa() => overlay.IsVisible=false;
    void OpenSettings() => Process.Start(new ProcessStartInfo("http://127.0.0.1:8720/"){UseShellExecute=true});
    void Go(string name,bool clear=true)
    {
        if(clear && !string.IsNullOrEmpty(search.Text))search.Text="";
        if(name!="每日排程")draft=null;
        page=name; error=""; content.Offset=default; Navigate(); Render();
    }
    void Navigate()
    {
        navigation.Children.Clear();
        foreach(var (icon,name) in new[]{("\uE80F","總覽"),("\uE9D5","任務"),("\uE768","單項執行"),
            ("\uE823","每日排程"),("\uE9F9","執行紀錄"),("\uE897","使用說明"),("\uE895","版本更新")})
            navigation.Children.Add(Nav(icon,name,()=>Go(name)));
    }

    async Task Refresh()
    {
        if (loading || sending) return;
        loading=true;
        int request=generation;
        try {
            var data=JObject.Parse(await Client.GetStringAsync("state"));
            if(request!=generation || sending) return;
            if ((string)data["kind"]!="desk" || (bool?)data["local"]!=true) throw new InvalidDataException();
            state=data; online=true;
        } catch(Exception) {
            if(request!=generation) return;
            online=false;
        } finally {loading=false;}
        var next=DateTime.Now.Hour+"|"+online+"|"+state["env"]?["code"]+"|"+state["settings"]?["schedule"]+"|"+Modes+"|"+Job+"|"+state["log"]?["count"]+"|"+state["update"];
        if(next!=stamp){ stamp=next; Render(); }
    }

    async void Send(string path,object body)
    {
        if(sending || !online) return;
        sending=true; generation++; error=""; Render();
        try {
            using var req=new HttpRequestMessage(HttpMethod.Post,path);
            req.Headers.Add("X-HSR","1");
            req.Content=new StringContent(Newtonsoft.Json.JsonConvert.SerializeObject(body),Encoding.UTF8,"application/json");
            using var res=await Client.SendAsync(req);
            var result=JObject.Parse(await res.Content.ReadAsStringAsync());
            if(!res.IsSuccessStatusCode || (bool?)result["ok"]!=true)
                error=(string)result["error"]??"操作未完成";
        } catch(Exception) {error="無法確認結果，請先查看執行紀錄。";}
        finally {sending=false;stamp="";await Refresh();Render();}
    }
    void Start(string task)
    {
        if(!Running) Send("start",new{task});
    }
    void Stop() => Send("control",new{action="stop"});

    static IBrush Brush(string hex)=>SolidColorBrush.Parse(hex);
    static Grid GridOf(string cols,string rows)=>new(){ColumnDefinitions=new ColumnDefinitions(cols),RowDefinitions=new RowDefinitions(rows)};
    static void Add(Grid target,Control child,int col=0,int row=0)
    { Grid.SetColumn(child,col);Grid.SetRow(child,row);target.Children.Add(child); }
    static StackPanel Stack(int gap=0)=>new(){Spacing=gap};
    static StackPanel Row(int gap=0)=>new(){Spacing=gap,Orientation=Orientation.Horizontal,VerticalAlignment=VerticalAlignment.Center};
    static TextBlock Text(string label,double size=14,string color=Ink,bool bold=false)=>new(){
        Text=label,FontFamily=Font,FontSize=size,Foreground=Brush(color),FontWeight=bold?FontWeight.Bold:FontWeight.Normal,
        TextTrimming=TextTrimming.CharacterEllipsis,VerticalAlignment=VerticalAlignment.Center};
    static TextBlock Symbol(string icon,string color=Ink,int size=17) {
        var symbol=Text(icon,size,color);symbol.FontFamily=Icons;return symbol;
    }
    static Border Box(Control child,string color=Paper,double radius=12,double pad=0,
                      double width=double.NaN,double height=double.NaN,bool edge=false)
    {
        if(!double.IsNaN(width))child.HorizontalAlignment=HorizontalAlignment.Center;
        return new Border{Child=child,Background=Brush(color),CornerRadius=new CornerRadius(radius),Padding=new Thickness(pad),
            Width=width,Height=height,BorderThickness=new Thickness(edge?1:0),BorderBrush=Brush(Edge)};
    }
    static Border Card(Control child,double pad=18)=>Box(child,Paper,12,pad,edge:true);
    static Button Button(string label,Action action,bool primary=false,string icon="",bool enabled=true)
    {
        var line=Row(8);
        if(icon!="")line.Children.Add(Symbol(icon,primary?Paper:Ink,15));
        line.Children.Add(Text(label,14,primary?Paper:Ink,true));
        var button=new Button{Content=line,Background=Brush(primary?Pink:Paper),Foreground=Brush(primary?Paper:Ink),
            Padding=new Thickness(13,8),CornerRadius=new CornerRadius(7),MinHeight=36,
            BorderBrush=Brush(primary?Pink:"#D9DDEA"),BorderThickness=new Thickness(1),
            HorizontalContentAlignment=HorizontalAlignment.Center,Cursor=new Cursor(StandardCursorType.Hand),IsEnabled=enabled};
        button.Click+=(_,_)=>action();
        return button;
    }
    Button Nav(string icon,string name,Action action)
    {
        bool selected=name==page;
        var button=Button(name,action,false,icon);
        button.HorizontalAlignment=HorizontalAlignment.Stretch;
        button.HorizontalContentAlignment=HorizontalAlignment.Left;
        button.Background=Brush(selected?"#FCE2EF":"Transparent");
        button.BorderThickness=new Thickness(0);
        button.Height=44;
        if(button.Content is StackPanel sp){
            sp.Spacing=14;
            foreach(var child in sp.Children.OfType<TextBlock>())child.Foreground=Brush(selected?Pink:"#343D53");
        }
        return button;
    }
    static Border Pill(string text,string color=Pink,string bg="#FDE9F1")
    {
        var box=Box(Text(text,12,color,true),bg,13);
        box.HorizontalAlignment=HorizontalAlignment.Left;box.VerticalAlignment=VerticalAlignment.Center;
        box.Padding=new Thickness(10,4);return box;
    }
}
