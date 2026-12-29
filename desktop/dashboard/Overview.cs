// SPDX-License-Identifier: AGPL-3.0
using System;
using System.Linq;
using System.Collections.Generic;
using Avalonia;
using Avalonia.Controls;
using Avalonia.Layout;
using Avalonia.Media;
using Newtonsoft.Json.Linq;

namespace MFAAvalonia.Desktop;

internal sealed partial class Dashboard
{
    static readonly (string key,string label,string icon)[] Items={
        ("daily","每日實訓","\uE9D5"),("power","開拓力消耗","\uE945"),("echo","歷戰餘響","\uE823"),
        ("divergent","差分宇宙","\uE774"),("currencywars","貨幣戰爭","\uE8C7"),
        ("moc","混沌回憶","\uE7C1"),("pf","虛構敘事","\uE8F1"),("as","末日幻影","\uE734"),
        ("fight","鋤大地","\uE81D"),("grow","角色養成","\uE77B"),("side","支線任務","\uE8AB"),
        ("main","主線任務","\uE8A5"),("claims","獎勵領取","\uE719"),("events","限時活動","\uE787"),
        ("chests","寶箱探索","\uE721")};
    int Count => Items.Count(x=>Enabled(x.key));
    string Code => (string)state["env"]?["code"];
    string Schedule => (string)state["settings"]?["schedule"];
    bool Free => online && !sending && !Running;
    string draft;
    static TextBlock Paragraph(string s){
        var t=Text(s,14,Muted);t.TextWrapping=TextWrapping.Wrap;t.TextTrimming=TextTrimming.None;return t;
    }
    Control Hero(){
        var grid=GridOf("*","*");
        var box=Box(grid,radius:16);
        box.Background=new LinearGradientBrush{
            StartPoint=new RelativePoint(0,0,RelativeUnit.Relative),EndPoint=new RelativePoint(1,0.7,RelativeUnit.Relative),
            GradientStops=new GradientStops{new GradientStop(Color.Parse("#FFE4EF"),0),
                new GradientStop(Color.Parse("#EFE8FF"),.54),new GradientStop(Color.Parse("#D8EEFF"),1)}};
        Add(grid,new Image{Source=mascot,Height=compact?145:182,Stretch=Stretch.Uniform,
            HorizontalAlignment=HorizontalAlignment.Right,Margin=new Thickness(0,0,compact?4:25,0)});
        var line=Stack(8);line.Margin=new Thickness(compact?18:26,18);
        var hour=DateTime.Now.Hour;
        string hello=hour<5?"夜深了":hour<11?"早安":hour<14?"午安":hour<18?"下午好":"晚上好";
        line.Children.Add(online?Pill(Running?"●  執行中":"●  服務已連線","#147660","#E0F8EE"):Pill("●  服務離線"));
        line.Children.Add(Text(hello+"，開拓者",compact?24:28,Ink,true));
        line.Children.Add(Text(Running?(string)Job["title"]:$"已選擇 {Count} 項任務   ·   "+(Schedule==null?"尚未設定排程":"每日 "+Schedule+" 執行"),14,Muted));
        var buttons=Row(9);buttons.Margin=new Thickness(0,5,0,0);
        if(Running){
            buttons.Children.Add(Button("停止執行",Stop,true,"\uE71A",online&&!sending));
            if((bool?)Job["waiting"]==true)buttons.Children.Add(Button("繼續",()=>Send("control",new{action="resume"})));
            buttons.Children.Add(Button("查看紀錄",()=>Go("執行紀錄")));
        }else{
            buttons.Children.Add(Code=="elsewhere"?Button("助手忙碌",()=>{},true,"\uE823",false):Code=="ok"?Button("開始執行",()=>Start("all"),true,"\uE768",Free&&Count>0):
                Button("設定助手",OpenSettings,true,"\uE713",online));
            buttons.Children.Add(Button("單項執行",()=>Go("單項執行"),false,"\uE8FB"));
            if(!compact)buttons.Children.Add(Button("編輯任務",()=>Go("任務")));
        }
        line.Children.Add(buttons);Add(grid,line);return box;
    }
    Control Stats(){
        var grid=GridOf("*,*,*,*","*");
        var steps=Job["steps"] as JArray??new JArray();
        int done=steps.Count(x=>(string)x["state"]=="success");
        string env=Code switch{"ok"=>"已就緒","missing"=>"尚未安裝","consent"=>"待確認","game"=>"待指定路徑",
            "elsewhere"=>"忙碌中","broken"=>"檢查失敗",_=>"檢查中"};
        void Stat(int col,string label,string value,string icon,string color,double ratio){
            var s=Stack(8);var row=Row(7);
            row.Children.Add(Symbol(icon,color));row.Children.Add(Text(label,13,Muted,true));s.Children.Add(row);
            s.Children.Add(Text(online?value:"離線",compact?17:20,Ink,true));
            var bar=new Grid{Height=4};Add(bar,Box(new Grid(),"#EEF1F7",2));
            if(online&&ratio>0){
                bar.ColumnDefinitions=new ColumnDefinitions{new ColumnDefinition(ratio,GridUnitType.Star),new ColumnDefinition(1-ratio,GridUnitType.Star)};
                var bg=bar.Children[0];Grid.SetColumnSpan(bg,2);Add(bar,Box(new Grid(),color,2));
            }
            s.Children.Add(bar);var b=Card(s,compact?12:16);b.Margin=new Thickness(col==0?0:6,0,col==3?0:6,0);Add(grid,b,col);
        }
        Stat(0,"已選任務",$"{Count} / {Items.Length}","\uE9D5","#E56097",(double)Count/Items.Length);
        Stat(1,"完成步驟",$"{done} / {steps.Count}","\uE9F5",Blue,(double)done/Math.Max(steps.Count,1));
        Stat(2,"三月七助手",env,"\uE7F4","#8567C8",Code=="ok"?1:0);
        Stat(3,"每日排程",Schedule??"未啟用","\uE823","#209882",Schedule==null?0:1);
        return grid;
    }
    Control Tasks(bool home){
        var list=Stack(8);var head=GridOf("*,Auto","Auto");
        Add(head,Text(home?"已選任務":"任務清單",18,Ink,true));
        if(home)Add(head,Button("編輯",()=>Go("任務"),false,"\uE70F"),1);
        else Add(head,Pill($"已選 {Count} 項"),1);
        list.Children.Add(head);
        if(!home && Schedule!=null)list.Children.Add(Paragraph("請先停用每日排程，再修改任務清單。"));
        int n=0;
        foreach(var (key,label,icon) in Items){
            bool selected=Enabled(key);
            if(home?!selected:!label.Contains(search.Text?.Trim()??""))continue;
            var row=GridOf("44,*,Auto","Auto");row.Margin=new Thickness(0,4);
            bool alt=n++%2==1;
            Add(row,Box(Symbol(icon,alt?Blue:Pink),alt?"#EAF2FE":"#FDEAF3",9,0,34,34));
            Add(row,Text(label,15,Ink,true),1);
            if(home)Add(row,Pill("已選取"),2);
            else Add(row,Button(selected?"已加入":"加入",()=>Send("settings",new{modes=new Dictionary<string,bool>{{key,!selected}}}),
                selected,selected?"\uE73E":"\uE710",Free&&Schedule==null),2);
            list.Children.Add(row);
        }
        if(n==0)list.Children.Add(Paragraph(home?"按「編輯」選擇要執行的任務。":"找不到相符的任務。"));
        return Card(list);
    }
}
