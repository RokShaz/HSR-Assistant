import json
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
from bot.hoyolab import parse, import_data, pieces
from core import Problem, Base
import planner as P


def sample():
    panel = ("黃泉 60級 光錐 淵環 60級 疊影1階 行跡 4 6 6 6 角色屬性 "
             "生命值 1100 +501 1602 攻擊力 700 +250 950 防禦力 450 450 速度 101 101 "
             "暴擊率 5.2% 暴擊傷害 55.4% 遺器屬性 頭部 +15 生命值 705 速度 2 6 暴擊率 2.9% "
             "手部 攻擊力 22 暫未裝備遺器 暫未裝備遺器 暫未裝備遺器 暫未裝備遺器")
    return dict(format="hsr-lab-1",uid="800000001",count=1,at=datetime.now(timezone.utc).isoformat(),
                notes=["210/300","每日實訓","50/500"],rows=[dict(rank=1,panel=panel.split())])


class RecordTests(unittest.TestCase):
    def setUp(self):
        self.guide=dict(characters={"1308":dict(cn="黄泉",tw="黃泉",path="虚无")},
                        cones={"1":dict(cn="渊环",tw="淵環",path="虚无",rarity=3)})
        self.data=sample()

    def test_visible_fields(self):
        result=parse(self.guide,self.data,{})
        hero=result["characters"][0]
        self.assertEqual(P.identify(self.guide,hero),"1308")
        self.assertEqual(hero["stats"],[1602,950,450,101,5.2,55.4])
        self.assertEqual(hero["eidolon"],1)
        self.assertEqual(hero["light_cone"]["superimposition"],1)
        self.assertEqual(hero["skills"][1]["level"],6)
        head,hands=hero["relics"]["pieces"]
        self.assertEqual(head["sub_stats"][0]["value"],6)
        self.assertIsNone(hands["level"])
        self.assertEqual(result["notes"]["每日實訓"],"50/500")

    def test_mismatch_is_unknown(self):
        self.data["rows"][0]["panel"][15]="9999"
        self.assertTrue(parse(self.guide,self.data,{})["warnings"])
        self.assertIsNone(pieces(["遺器屬性","頭部"]))
        self.assertEqual(pieces(["暫未裝備遺器"]),{"pieces":[]})

    def test_paths_and_incomplete(self):
        self.guide["characters"]["2"]=dict(cn="黄泉",tw="黃泉（存護）",path="存护")
        with self.assertRaises(Problem):
            parse(self.guide,self.data,{})
        self.assertEqual(parse(self.guide,self.data,{"黃泉":"虛無"})["characters"][0]["path"],"虚无")
        self.data["count"]=2
        with self.assertRaises(Problem):
            parse(self.guide,self.data,{})

    def test_no_write_on_invalid_uid_or_stale(self):
        engine=Mock(guide=self.guide)
        for uid in ["800000002","../../x","800000001"]:
            if uid==self.data["uid"]:
                self.data["at"]="2020-01-01T00:00:00Z"
            with self.assertRaises(Problem):
                import_data(engine,dict(snapshot=self.data,confirm=uid))
        engine.activate_lab.assert_not_called()


class ScanTests(unittest.TestCase):
    def test_no_visual_guess(self):
        from bot.census import rank_text
        from types import SimpleNamespace as Box
        def read(*items):
            return rank_text(Box(texts=[Box(text=s,score=q) for s,q in items]))
        self.assertIsNone(read(("星魂",1),("第3星魂",1)))
        self.assertIsNone(read(("星魂 4/6",.5)))
        self.assertIsNone(read(("星魂 4/6",1),("星魂 5/6",1)))
        self.assertEqual(read(("已解鎖星魂 0/6",1)),0)
        self.assertEqual(read(("星魂 6/6",1)),6)


class PlanTests(unittest.TestCase):
    def test_real_planner(self):
        from bot.hoyolab import summary
        with open(Path(__file__).resolve().parents[1]/"data/guide.json", encoding="utf8") as f:
            guide=json.load(f)
        if not guide.get("cones"):
            self.skipTest("需要完整攻略")
        record=parse(guide,sample(),{})
        plan=P.make_plan(guide,record,P.Domains({},{}))
        gaps=plan["builds"]["1308"]["gaps"]
        self.assertFalse(any("套" in g["text"] for g in gaps))
        self.assertTrue(any("次元球" in g["text"] for g in gaps))
        card=summary(record["characters"][0])
        self.assertIn("手部 ?",card["slots"])
        self.assertIn("次元球 空",card["slots"])
        self.assertNotIn(record["uid"],json.dumps(card))


class HintTests(unittest.TestCase):
    def test_no_account_in_lumine(self):
        from bot.hoyolab import advice,hint
        guide=dict(characters={"1308":dict(cn="黄泉",tw="黃泉",path="虚无")})
        r=sample()
        r["characters"]=[dict(name="黄泉",level=60,seen="private",relics=dict(pieces=[]))]
        r["exported_at"]=r["at"]
        p=dict(queue=[dict(cid="1308")],builds={"1308":{"score":.54}})
        msg=hint(advice(guide,r,p))
        self.assertIn("黃泉60級缺6件",msg)
        self.assertNotIn(r["uid"],msg)
        self.assertNotIn("private",msg)
        r["exported_at"]="2020-01-01T00:00:00+00:00"
        self.assertFalse(advice(guide,r,p))


class BridgeTests(unittest.TestCase):
    def test_navigation(self):
        import subprocess
        subprocess.run(["node",str(Path(__file__).with_name("lab_reader.cjs"))],check=True,timeout=15)

    def test_account_isolation_and_reload(self):
        from core import save_json
        with open(Path(__file__).resolve().parents[1]/"data/guide.json",encoding="utf8") as f:
            guide=json.load(f)
        if not guide.get("cones"):
            self.skipTest("需要完整攻略")
        with tempfile.TemporaryDirectory() as folder:
            class Phone(Base):
                kind="phone"
            root=Path(folder)
            save_json(root/"data"/"guide.json",guide)
            e=Phone(root)
            for uid in ("800000001","800000002"):
                payload=sample()
                payload["uid"]=uid
                e.state["sent"]=[1]
                import_data(e,dict(snapshot=payload,confirm=uid))
                self.assertNotIn("sent",e.state)
                self.assertIn("1308",e.plan["builds"])
                self.assertEqual(Phone(root).lab["uid"],uid)
            self.assertEqual(len(list((e.user/"hoyolab").glob("*.json"))),2)


class SwitchingTests(unittest.TestCase):
    def test_saved_account_switch(self):
        from bot.hoyolab import switch_account, saved_accounts, profile
        from core import save_json
        from unittest.mock import patch
        guide=json.loads((Path(__file__).resolve().parents[1]/"data/guide.json").read_text("utf8"))
        if not guide.get("cones"):
            self.skipTest("需要完整攻略")
        class Phone(Base):
            kind="phone"
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            save_json(root/"data/guide.json",guide)
            e=Phone(root)
            a,b="800001234","900001234"
            for i,uid in enumerate([a,b],1):
                payload=sample()
                payload.update(uid=uid,slot=i)
                payload["rows"][0]["rank"]=i
                import_data(e,dict(snapshot=payload,confirm=uid))
                self.assertNotIn("grown_at",e.state)
                e.state.update(grown_at=i,sent=[i])
                e.save_state()
            e=Phone(root)
            self.assertNotIn(a,json.dumps(saved_accounts(e)))
            self.assertEqual([r["slot"] for r in saved_accounts(e)], [1,2])
            for invalid in ("1234","../00001","800000000",None):
                with self.assertRaises(Problem):
                    switch_account(e,invalid)
            for invalid in (0,6,False,"1"):
                with self.assertRaises(Problem):
                    profile(invalid)
            e.rung=True
            with self.assertRaises(Problem):
                switch_account(e,a)
            e.rung=False
            e.settings["schedule"]="02:30"
            with self.assertRaises(Problem):
                switch_account(e,a)
            e.settings["schedule"]=None
            with patch.object(e,"save_state",side_effect=OSError("test")), self.assertRaises(OSError):
                switch_account(e,a)
            self.assertEqual(Phone(root).plan["panel"]["1308"]["rank"],2)
            self.assertEqual(e.lab["uid"],b)
            for uid,rank in [(a,1),(b,2)]:
                switch_account(e,uid)
                self.assertEqual(e.roster["uid"],uid)
                self.assertEqual(e.plan["panel"]["1308"]["rank"],rank)
                self.assertEqual(e.state["sent"],[rank])
                self.assertEqual(Phone(root).state["grown_at"],rank)
            record=json.loads((e.user/"hoyolab"/(a+".json")).read_text("utf8"))
            record["exported_at"]="2020-01-01T00:00:00+00:00"
            save_json(e.user/"hoyolab"/(a+".json"),record)
            with self.assertRaises(Problem):
                switch_account(e,a)
            self.assertEqual(e.lab["uid"],b)


class EquipmentReviewTests(unittest.TestCase):
    def setUp(self):
        self.guide=json.loads((Path(__file__).resolve().parents[1]/"data/guide.json").read_text("utf8"))
        self.hero=dict(source="hoyolab",path="丰饶",level=70,light_cone={"path":"丰饶"},
            skills=[dict(type=k,level=6) for k in ("战技","终结技","天赋")],
            relics={"pieces":[dict(slot=s,level=15) for s in P.SLOT_TW]})

    def test_missing_or_unknown(self):
        self.assertFalse(P.equipment_issues(self.hero,True))
        self.assertIn("遺器待補讀",P.equipment_issues(dict(self.hero,relics=None),True))
        self.assertIn("未裝遺器",P.equipment_issues(dict(self.hero,relics={"pieces":[]}),True))
        self.assertIn("缺光錐",P.equipment_issues(dict(self.hero,light_cone=None),True))
        self.assertIn("光錐待確認",P.equipment_issues(dict(self.hero,unread=["cone"]),True))
        self.assertIn("光錐命途不符",P.equipment_issues(dict(self.hero,light_cone={"path":"巡猎"}),True))
        self.hero["relics"]["pieces"]=self.hero["relics"]["pieces"][:4]
        self.assertEqual(P.equipment_issues(self.hero,True),["缺次元球、連結繩"])

    def test_no_assumed_five_star_cap(self):
        self.hero["relics"]["pieces"][0]["level"]=12
        gaps=P.evaluate(self.guide,"1211",self.hero)["gaps"]
        self.assertFalse(any("+15" in g["text"] for g in gaps))
        self.assertTrue(any("強化上限" in g["text"] for g in gaps))

    def test_sustain(self):
        for s in self.hero["skills"]:
            s["level"]=2
        self.assertTrue(P.equipment_issues(self.hero,True))
        self.assertFalse(P.equipment_issues(self.hero,False))

    def test_memory(self):
        data=sample()
        a=data["rows"][0]["panel"]
        a[0]="開拓者"
        a[7:11]=["7","12","12","12","7","7"]
        record=parse(self.guide,data,{"開拓者":"記憶"})
        h=record["characters"][0]
        self.assertEqual([s["type"] for s in h["skills"]][-2:],["忆灵技","忆灵天赋"])
        self.assertNotIn("trace",h["unread"])
        h.update(skills=[],unread=["trace","cone"])
        restored=P.load_roster(self.guide,record)[0]["8007"]
        self.assertEqual(len(restored["skills"]),6)
        self.assertEqual(restored["unread"],["cone"])
        self.assertFalse(P.memory_skills([1,1,1,1]))
        self.assertFalse(h["skills"])

    def test_blank_cone_blocks_high_average(self):
        heroes=[]
        for cid in ("1310","8005","1306","1301","1308","1211","1106","1004"):
            c=self.guide["characters"][cid]
            heroes.append(dict(self.hero,name=c["cn"],path=c["path"],is_trailblazer=cid.startswith("80"),
                               light_cone={"name":"test","path":c["path"],"level":80}))
        heroes[3]["light_cone"]=None
        plan=P.make_plan(self.guide,{"characters":heroes},P.Domains({},{}))
        self.assertTrue(all(t["ready"]>P.MIN_READY for t in plan["teams"]["moc"]))
        self.assertFalse(plan["ready"]["moc"])
        self.assertTrue(any("缺光錐" in s for t in plan["teams"]["moc"] for s in t["issues"]))
        planner=P.Planner(self.guide,P.load_roster(self.guide,{"characters":heroes})[0])
        self.assertGreater(planner.value("1310",["8005","1301"]),planner.value("1310",["1306","1301"]))

    def test_upgrade_active_snapshot(self):
        from core import save_json, LAB_RULES
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            save_json(root/"data/guide.json",self.guide)
            e=Base(root)
            data=sample()
            import_data(e,dict(snapshot=data,confirm=data["uid"]))
            before=e.lab["exported_at"]
            legacy={"ready":{"moc":True},"exported_at":before}
            save_json(e.user/"plan.json",legacy)
            upgraded=Base(root)
            self.assertEqual(upgraded.plan["lab_rules"],LAB_RULES)
            self.assertEqual(upgraded.plan["exported_at"],before)
            self.assertFalse(upgraded.plan["ready"]["moc"])
            self.assertEqual(upgraded.lab,e.lab)
            self.assertEqual(upgraded.state["lab_uid"],data["uid"])
            self.assertEqual(Base(root).plan,upgraded.plan)
            save_json(e.user/"plan.json",legacy)
            save_json(e.user/"hoyolab"/(data["uid"]+".json"),dict(e.lab,exported_at="2020-01-01T00:00:00+00:00"))
            expired=Base(root)
            self.assertIsNone(expired.plan)
            self.assertIn("重新讀取",expired.startup_notice)
