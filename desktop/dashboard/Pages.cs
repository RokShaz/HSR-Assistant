// SPDX-License-Identifier: AGPL-3.0
using System;
using System.Linq;
using Avalonia;
using Avalonia.Controls;
using Avalonia.Layout;
using Newtonsoft.Json.Linq;

namespace MFAAvalonia.Desktop;

internal sealed partial class Dashboard
{
    Control History(bool home){
        var panel=Stack(12);
        panel.Children.Add(Text(Running?"目前執行":"最近執行",18,Ink,true));
        var status=(string)Job["state"] switch{"done"=>"已完成","failed"=>"執行失敗","running"=>"執行中","stopped"=>"已停止",_=>"尚無執行紀錄"};
        panel.Children.Add(Pill(status,Blue,"#EAF1FF"));
        if(Job.HasValues){
            panel.Children.Add(Paragraph((string)Job["title"]));
            foreach(string key in new[]{"note","error"})
                if(!string.IsNullOrWhiteSpace((string)Job[key]))panel.Children.Add(Paragraph((string)Job[key]));
        }else panel.Children.Add(Paragraph(Code=="elsewhere"?"三月七助手正在處理其他工作，請等候完成。":Code=="ok"?"執行任務後，這裡會顯示結果。":"請先到詳細設定檢查助手和遊戲路徑。"));
        if(home)panel.Children.Add(Button("完整紀錄",()=>Go("執行紀錄"),false,"\uE9F9"));
        else{
            foreach(var step in Job["steps"] as JArray??new JArray()){
                var name=(string)step["state"] switch{"success"=>"完成","running"=>"進行中","failed"=>"失敗","skipped"=>"略過","stopped"=>"停止",_=>"等候"};
                panel.Children.Add(Paragraph(name+"    "+step["name"]));
            }
            panel.Children.Add(Text("調度日誌",16,Ink,true));
            foreach(var line in (state["log"]?["lines"] as JArray??new JArray()).Reverse())panel.Children.Add(Paragraph((string)line));
        }
        return Card(panel);
    }
    Control Shortcuts(){
        var panel=Stack(12);panel.Children.Add(Text("快捷操作",18,Ink,true));
        var grid=GridOf("*,*","Auto,Auto");
        void Link(int col,int row,string icon,string label,Action action){
            var b=Button(label,action,false,icon);b.HorizontalAlignment=HorizontalAlignment.Stretch;
            b.Padding=new Thickness(4,9);b.Margin=new Thickness(2);Add(grid,b,col,row);
        }
        Link(0,0,"\uE823","排程",()=>Go("每日排程"));Link(1,0,"\uE713","設定",OpenSettings);
        Link(0,1,"\uE897","說明",()=>Go("使用說明"));Link(1,1,"\uE8F1","工作台",ShowMfa);
        panel.Children.Add(grid);return Card(panel);
    }
    void Render(){
        var root=Stack(14);root.Margin=new Thickness(compact?16:24,18);
        if(!online)root.Children.Add(Paragraph("調度服務已離線，正在嘗試重新連線。請從 start.bat 開啟程式。"));
        if(error!="")root.Children.Add(Paragraph(error));
        if(page=="總覽"){
            root.Children.Add(Hero());root.Children.Add(Stats());
            var grid=GridOf("1.35*,14,*","Auto");
            Add(grid,Tasks(true));
            var right=Stack(14);right.Children.Add(History(true));right.Children.Add(Shortcuts());Add(grid,right,2);
            root.Children.Add(grid);
        }else{
            var header=GridOf("*,Auto","Auto");Add(header,Text(page,24,Ink,true));
            if(Running)Add(header,Button("停止執行",Stop,true,"\uE71A",online&&!sending),1);
            root.Children.Add(header);
            if(page=="任務")root.Children.Add(Tasks(false));
            if(page=="執行紀錄")root.Children.Add(History(false));
            if(page=="單項執行"){
                if(Code=="elsewhere")root.Children.Add(Paragraph("助手忙碌中，請等候目前工作完成。"));
                else if(Code!="ok")root.Children.Add(Button("設定助手",OpenSettings,true));
                foreach(var task in state["tasks"] as JArray??new JArray()){
                    string key=(string)task["id"];var row=GridOf("*,Auto","Auto");
                    Add(row,Text((string)task["name"],16,Ink,true));
                    Add(row,Button("執行",()=>Start(key),true,"\uE768",Free&&Code=="ok"),1);root.Children.Add(Card(row,12));
                }
            }
            if(page=="每日排程"){
                var s=Stack(16);s.Children.Add(Text(Schedule==null?"尚未啟用":"每日 "+Schedule+" 執行",18,Ink,true));
                s.Children.Add(Paragraph("使用電腦本機時間，請保持調度台開啟。到點會自動執行已選任務。"));
                var input=new TextBox{Text=draft??Schedule??"08:00",Width=130,MaxLength=5,HorizontalAlignment=HorizontalAlignment.Left};
                input.TextChanged+=(_,_)=>draft=input.Text;
                s.Children.Add(input);var buttons=Row(10);
                buttons.Children.Add(Button("儲存排程",()=>{
                    if(!TimeOnly.TryParseExact(input.Text,"HH:mm",System.Globalization.CultureInfo.InvariantCulture,System.Globalization.DateTimeStyles.None,out _)){
                        error="請輸入有效時間，例如 08:30。";Render();return;
                    }
                    Send("settings",new{schedule=input.Text});
                },true,"",Free&&Count>0));
                buttons.Children.Add(Button("停用排程",()=>Send("settings",new{schedule=(string)null}),false,"",Free&&Schedule!=null));
                s.Children.Add(buttons);root.Children.Add(Card(s));
            }
            if(page=="版本更新"){
                var s=Stack(14);
                var update=state["update"] as JObject??new JObject();
                string phase=(string)update["phase"];
                bool pending=phase=="checking" || phase=="downloading" || phase=="installing" || phase=="restart";
                s.Children.Add(Text("星鐵調度台  ·  Windows x64",18,Ink,true));
                s.Children.Add(Pill("目前版本  "+(string)update["current"],Blue,"#EAF1FF"));
                s.Children.Add(Paragraph((string)update["message"]??"等待版本資訊…"));
                if(phase=="downloading")
                    s.Children.Add(new ProgressBar{Maximum=100,Value=(int?)update["percent"]??0});
                var actions=Row(10);
                actions.Children.Add(Button("檢查更新",()=>Send("updates",new{action="check"}),false,"\uE72C",online&&!sending&&!pending));
                if(phase=="available")
                    actions.Children.Add(Button("下載新版",()=>Send("updates",new{action="download"}),true,"\uE896",online&&!sending));
                if(phase=="ready")
                    actions.Children.Add(Button("準備安裝",()=>Send("updates",new{action="install"}),true,"\uE895",Free));
                if(phase=="restart")
                    actions.Children.Add(Button("關閉並重啟",()=>mainWindow.Close(),true,"\uE777",Free));
                s.Children.Add(actions);
                s.Children.Add(Paragraph("從 GitHub 下載完整整合包，核對 SHA-256 後才可安裝。請先停止任務。更新時保留 userdata 和 MFA 設定，舊程式會留在 .hsr-backup- 開頭的資料夾。"));
                root.Children.Add(Card(s));
            }
            if(page=="使用說明"){
                var s=Stack(16);
                foreach(var line in new[]{"1   開啟「詳細設定」，在本機網頁完成三月七助手設定，確認遊戲路徑。",
                    "2   在「任務」加入或移除項目，變更會自動儲存。按 Ctrl + K 可搜尋。",
                    "3   回到總覽按「開始執行」，或在「單項執行」選擇一項。執行中可隨時要求停止。",
                    "4   MFA 工作台保留進階操作。請勿同時啟動多個工作。"})
                    s.Children.Add(Paragraph(line));
                s.Children.Add(Button("詳細設定",OpenSettings,true));root.Children.Add(Card(s));
            }
        }
        content.Content=root;
    }
}
