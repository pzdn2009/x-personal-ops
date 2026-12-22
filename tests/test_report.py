import csv
import json
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from PIL import Image
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/x-daily-report/scripts"))
from report import render, validate, diff, fmt
from history import archive, read
from style import identity, ZH, portrait_id
from overview import overview


class ReportTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.data = dict(handle="@Example", name="Example", mode="public", followers=21,
                         as_of="2026-01-01T15:00+08:00", day={"date": "2026-01-01"})

    def run_report(self, *, avatar=None, **fields):
        data = dict(self.data, **fields)
        validate(data)
        path = archive(data, self.root, avatar, None, render)
        with Image.open(path) as im:
            self.assertEqual(im.size, (2400, 3000))
        return read(path.with_name("snapshot.json"))

    def test_history(self):
        first = self.run_report()
        self.assertNotIn("previous", first)
        self.run_report(followers=25)
        self.run_report(as_of="2026-01-01T13:00+08:00", followers=17)
        next_day = self.run_report(handle="example", as_of="2026-01-02T08:00+08:00",
                                   day={"date": "2026-01-02"}, followers=22)
        self.assertEqual(next_day["previous"]["followers"], 25)
        folder = self.root / "example/public"
        self.assertEqual(len(list(folder.rglob("snapshot.json"))), 4)
        with (folder / "daily.csv").open(encoding="utf-8-sig") as f:
            self.assertEqual([r["followers"] for r in csv.DictReader(f)], ["25", "22"])
        self.assertNotIn("previous", self.run_report(handle="other", as_of="2026-01-01T19:00+08:00"))
        self.assertNotIn("previous", self.run_report(mode="personal", as_of="2026-01-01T19:00+08:00"))

    def test_style(self):
        photo = self.root / "blue.png"
        Image.new("RGB", (200, 250), "#214BC1").save(photo)
        first = self.run_report(avatar=photo, bio="health", topics="Fitness")
        self.assertEqual(first["style"]["motif"], "pulse")
        self.assertNotEqual(first["style"]["accent"], identity("health")["accent"])
        self.assertEqual(first["style"]["ink"], identity("health")["ink"])
        self.assertNotIn("bio", first)
        self.assertEqual(first["style"], self.run_report()["style"])
        self.assertEqual(self.run_report(bio="technology")["style"]["motif"], "grid")

    def test_no_default_account(self):
        for missing in (None, "", "@"):
            with self.assertRaisesRegex(ValueError, "handle"):
                validate(dict(self.data, handle=missing))
        data = dict(self.data, lang="en", handle="@First", mode="personal")
        del data["name"]
        first = archive(data, self.root, None, None, render)
        self.assertEqual(list(first.parent.glob("*.png")), [first])
        with self.assertRaises(ValueError):
            validate(dict(data, lang="both"))
        self.assertEqual(len(list(self.root.rglob("snapshot.json"))), 1)
        self.assertEqual(read(first.with_name("snapshot.json"))["handle"], "@First")

    def test_profile_replaces_fallback(self):
        self.run_report()
        photo = self.root / "portrait.png"
        image = Image.new("RGB", (100,100), "#101010")
        image.paste("#FDA900", (0,0,30,100))
        image.save(photo)
        profile = self.run_report(avatar=photo, bio="AI", topics_en="Tech")
        self.assertTrue(profile["style"]["dark"])
        self.assertEqual(profile["style"]["motif"], "grid")
        self.assertEqual(self.run_report(lang="en")["topics_en"], "Tech")
        other = self.run_report(handle="second")
        self.assertFalse(other["style"].get("dark"))
        self.assertFalse(other["topics_en"])

    def test_period(self):
        summary = dict(mode="period", handle="fixture", followers=25, active_24h=23,
                       period=dict(start="2026-01-01", end="2026-01-07", impressions=56, shares=0))
        for lang in ("zh","en"):
            self.assertEqual(render(dict(summary,lang=lang)).size, (2400,3000))
        for fields in [dict(day=self.data["day"]), dict(active_24h=26), dict(verified=26),
                       dict(period=dict(summary["period"], end="2026-01-01"))]:
            with self.assertRaises(ValueError):
                validate(dict(summary, **fields))
        with self.assertRaises(ValueError):
            archive(summary, self.root, None, None, render)
        self.assertFalse(list(self.root.iterdir()))

    def test_offline_csv(self):
        export = self.root / "account.csv"
        export.write_text('Date,Impressions,Engagements,New follows,Unfollows,Create Post,Replies\n'
                          '"Fri, Jan 09, 2026","1,200",40,5,0,2,3\n'
                          '2026-01-01,100,12,3,2,0,0\n2026-01-07,0,0,0,0,,0', encoding="utf-8-sig")
        data = overview(export, "@Test")
        self.assertEqual(data["day"], dict(date="2026-01-09", impressions=1200, engagements=40,
                         follows=5, unfollows=0, posts=2, replies_received=3, engagement_rate_pct=3.33))
        self.assertEqual(len(data["trend"]), 7)
        self.assertIsNone(data["trend"]["2026-01-08"])
        self.assertEqual(data["trend"]["2026-01-07"], 0)
        previous = overview(export, "Test", "2026-01-07")
        self.assertNotIn("engagement_rate_pct", previous["day"])
        self.assertNotIn("2026-01-09", previous["trend"])
        self.assertNotIn("posts", previous["day"])
        with self.assertRaises(ValueError):
            overview(export, "Test", "2026-01-08")
        with self.assertRaises(ValueError):
            overview(export)
        for lang in ("zh", "en"):
            path = archive(dict(data,lang=lang), self.root, None, None, render)
            self.assertEqual(list(path.parent.glob("*.png")), [path])
            self.assertEqual(read(path.parent / "snapshot.json")["lang"], lang)
        self.assertFalse((self.root / "test/personal").exists())

    def test_csv_identity_and_invalid_rows(self):
        export = self.root / "input.csv"
        header = "Date,Handle,Impressions\n"
        row = "2026-01-01,@one,100\n"
        export.write_text(header + row)
        self.assertEqual(overview(export)["handle"], "one")
        with self.assertRaises(ValueError):
            overview(export, "@two")
        for bad in (row, "2026-01-02,@two,12", "2026-01-02,@one,-1", "2026-01-02,@one,1,400"):
            export.write_text(header + row + bad)
            with self.assertRaises(ValueError):
                overview(export)
        cols = [next(k for k,v in ZH["csv_headers"].items() if v == key) for key in ("date", "impressions")]
        export.write_text(",".join(cols) + "\n2026/01/01,12", encoding="utf-8")
        self.assertEqual(overview(export, "one")["day"]["impressions"], 12)

    def test_poster_and_legacy_style(self):
        data = dict(self.data, mode="personal", verified=19, verified_goal=15,
                    previous={"as_of":"2026-01-01T12:00+08:00","verified":15,"followers":18},
                    rewards={"verified_home_90d":"1K","target":500000},
                    day=dict(self.data["day"], follows=5, unfollows=2, posts=1))
        for lang in ("zh", "en"):
            image = render(dict(data, lang=lang), style={"theme":"tech","paper":"#111113"})
            self.assertEqual(image.getpixel((10,10)), (255,249,237))
            self.assertEqual(image.getpixel((10,2900)), (18,20,22))
            self.assertEqual(image.getpixel((900,1772)), (32,119,88))
            self.assertEqual(image.getpixel((900,1587)), (169,155,129))
        with self.assertRaises(ValueError):
            validate(dict(data, verified_goal=-1))

    def test_account_art_is_private_and_dynamic(self):
        folder = self.root / "example/design"
        folder.mkdir(parents=True)
        path = folder / "public-zh.json"
        avatar = self.root / "avatar.png"
        Image.new("RGB", (120,120), "red").save(avatar)
        art = dict(handle="Example", portrait=portrait_id(avatar), labels=[
            dict(text="{followers}",x=130,y=150,size=72,width=340,color="#ffff00",slant=.1,angle=5)])
        path.write_text(json.dumps(art))
        Image.new("RGB", (2400,3000), "#112233").save(path.with_suffix(".png"))
        first = render(self.data, avatar, designs=self.root)
        next_image = render(dict(self.data, followers=83), avatar, designs=self.root)
        self.assertEqual(first.getpixel((0,0)),(17,34,51))
        region = (100,100,1300,800)
        self.assertNotEqual(first.crop(region).tobytes(), next_image.crop(region).tobytes())
        for change in (dict(handle="another"),dict(lang="en"),dict(mode="personal")):
            other = render(dict(self.data, **change), avatar, designs=self.root)
            self.assertNotEqual(other.getpixel((0,0)), (17,34,51))
        Image.new("RGB",(120,120),"blue").save(avatar)
        with self.assertRaisesRegex(ValueError,"Avatar changed"):
            render(self.data, avatar, designs=self.root)
        art["handle"] = "wrong"
        path.write_text(json.dumps(art))
        with self.assertRaisesRegex(ValueError,"different account"):
            render(self.data, avatar, designs=self.root)

    def test_first_design_and_offline_reuse(self):
        from style import save_design
        avatar = self.root / "avatar.png"
        Image.new("RGB", (200,200), "orange").save(avatar)
        args = (self.root, self.data, avatar, "Sunny and open", Image.new("RGB", (2400,3000), "#13afe3"),
                [dict(text="{followers}", x=60, y=80, size=44, width=460, color="black", font="serif")])
        def draw(**fields):
            return render(dict(self.data, **fields), designs=self.root, require_design=True)
        with self.assertRaisesRegex(ValueError, "Design missing"):
            draw()
        spec = save_design(*args)
        self.assertEqual(read(spec)["brief"], "Sunny and open")
        with self.assertRaises(FileExistsError):
            save_design(*args)
        first = draw()
        avatar.unlink()
        later = draw(handle="example", followers=54, bio="Changed")
        self.assertEqual(later.getpixel((0,0)), first.getpixel((0,0)))
        self.assertNotEqual(first.crop((0,0,900,400)).tobytes(), later.crop((0,0,900,400)).tobytes())
        for change in (dict(lang="en"),dict(mode="personal"),dict(handle="Other")):
            with self.assertRaisesRegex(ValueError, "Design missing"):
                draw(**change)

    def test_sample_totals(self):
        from report import sample_values
        rows = [dict(id="12", date="2026-01-01", likes=0, replies=3),
                dict(id="13", date="2025-12-30", likes=10)]
        validate(dict(self.data, sample=rows, pinned=dict(id="14", likes=100)))
        self.assertEqual(sample_values(rows), dict(sample_count="2", sample_likes="10",
                                                   sample_dates="2025.12.30 – 2026.01.01"))
        with self.assertRaises(ValueError):
            validate(dict(self.data, sample=[dict(id="12", date="2026-01-02")]))

    def test_boundaries(self):
        for overrides in [dict(example=True), dict(demo=True), dict(handle="../escape"), dict(verified=1),
                          dict(day=dict(date="2026-01-01", impressions=22)),
                          dict(sample=[{"id":"123"}], pinned={"id":"123"}),
                          dict(previous={"as_of":"2025-12-31T10:00+08:00"})]:
            with self.assertRaises(ValueError):
                self.run_report(**overrides)
        self.assertEqual(fmt(diff(0, 1), True), "-1")
        self.assertEqual(fmt(diff(0, 0)), "0")
        self.assertEqual(fmt(diff(0, None)), "—")


if __name__ == "__main__":
    unittest.main()
