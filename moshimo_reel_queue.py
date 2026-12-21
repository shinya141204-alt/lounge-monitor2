"""
moshimo_reel_queue.py - 3D Voxel "Moshimo Series" Instagram Reel & YouTube Shorts Queue Engine

Schedules and publishes pre-rendered 3D Voxel Moshimo `.mp4` episodes hosted under
`/static/reels/moshimo/` via Meta's Instagram Graph API (`@aiseki_navi1`), while exposing
1-click YouTube Shorts (`@aiseki_navi`) title, description/pinned-comment, and MP4 download
packages so cross-channel short-video publishing never stalls.

Anti-cannibalization & Moshimo-only continuity rules (6x/week Mon–Sat):
  1. When a Moshimo episode is due on the `20:00` JST slot (`Mon–Sat`, skipping Sunday rest days),
     it publishes that episode and marks `moshimo_posted_date:{biz_date}` + timestamp.
  2. Automatic live-headcount Reels (`instagram_poster.publish_live_reel_to_instagram`) are disabled
     by default (`moshimo_live_reel_fallback_enabled=0`) so 3-second-drop live Reels never dilute
     Instagram Reels watch-time or profile grid consistency (manual buttons remain available).
  3. Sunday (`weekday == 6`) is preserved as an algorithm rest day.
  4. Evergreen Winner Recycle (`moshimo_evergreen_recycle_enabled`, ON by default): once all fresh
     episodes have aired and `>= 21` days have elapsed since an episode's last post, `Tue/Thu`
     `20:00` slots automatically re-air top Moshimo episodes until new Season episodes are added.
"""

import datetime
import json
import logging
import os

import instagram_poster
import job_state
import reel_generator

_JST = datetime.timezone(datetime.timedelta(hours=9))
_REPO_DIR = os.path.dirname(os.path.abspath(__file__))

MOSHIMO_QUEUE_ENABLED_KEY = "moshimo_reel_queue_enabled"
MOSHIMO_EVERGREEN_CYCLE_KEY = "moshimo_evergreen_recycle_enabled"
MOSHIMO_LIVE_FALLBACK_KEY = "moshimo_live_reel_fallback_enabled"
MOSHIMO_CUSTOM_EPISODES_KEY = "moshimo_custom_episodes_v1"
MOSHIMO_EPISODE_DONE_PREFIX = "moshimo_reel_posted:"
MOSHIMO_EPISODE_LAST_TS_PREFIX = "moshimo_reel_last_ts:"
MOSHIMO_DATE_POSTED_PREFIX = "moshimo_posted_date:"

EVERGREEN_COOLDOWN_DAYS = 21

MOSHIMO_EPISODES = (
    {
        "ep_id": "ep1_vanished",
        "order": 1,
        "scheduled_date": "2026-11-14",
        "title": "もし日本から相席ラウンジが消えたら？",
        "youtube_title": "もし日本から相席ラウンジが消えたら？金曜23時の実測データで検証 #もしもシリーズ #雑学",
        "static_rel_path": "/static/reels/moshimo/moshimo_ep1_vanished.mp4",
        "duration_sec": 25.7,
        "related_column_path": "/guide/crowd-rush-paradox",
        "thumb_offset_ms": 500,
        "pinned_comment": (
            "あなたの街の金曜夜はどこに人があふれそうですか？\n"
            "▼ 全国63店舗のリアルタイム男女比はチャンネルトップ（@aiseki_navi）のリンク『相席ナビ』から"
        ),
        "caption": (
            "金曜23時、梅田のビルの中だけで913人（女性512名・男性401名）。\n"
            "新宿の587人と合わせると、たった2つの街だけで1,500人が同じ時間にビルの上にいます。\n\n"
            "もし一斉に消えたら、あなたの街の金曜夜はどこに人があふれそうですか？\n"
            "※全国63店舗のリアルタイム男女比はプロフィールの『相席ナビ』から見られます\n"
            "#もしもシリーズ #相席ラウンジ #梅田 #新宿 #雑学 #相席ナビ"
        ),
    },
    {
        "ep_id": "ep2_matching_app",
        "order": 2,
        "scheduled_date": "2026-11-16",
        "title": "もし日本からマッチングアプリが消えたら？",
        "youtube_title": "もし日本からマッチングアプリが消えたら？夜の街に起きること #もしもシリーズ #マッチングアプリ",
        "static_rel_path": "/static/reels/moshimo/moshimo_ep2_matching_app.mp4",
        "duration_sec": 30.0,
        "related_column_path": "/guide/app-fatigue-vs-lounge",
        "thumb_offset_ms": 500,
        "pinned_comment": (
            "アプリが消えたら街に出ますか？それとも何もしない派ですか？\n"
            "▼ 今の各ビルのリアル人数はチャンネルトップ（@aiseki_navi）のリンク『相席ナビ』から"
        ),
        "caption": (
            "国の調査（こども家庭庁）では、直近で結婚したカップルの4組に1組（25.1%）がアプリきっかけ。\n"
            "もし今夜アプリが消えたら、みんな一斉にリアルな街へ出ると思いますか？それとも何もしない派ですか？\n\n"
            "実はアプリがある今でも、週末ピークのビルの上には同時3,000人規模が集まっています。\n"
            "※今の各ビルのリアル人数はプロフィールの『相席ナビ』から\n"
            "#もしもシリーズ #マッチングアプリ #恋愛データ #雑学 #相席ナビ"
        ),
    },
    {
        "ep_id": "ep3_women_free",
        "order": 3,
        "scheduled_date": "2026-11-17",
        "title": "もし相席の「女性無料」が有料になったら？",
        "youtube_title": "もし相席ラウンジの「女性無料」が有料になったらどうなる？ #もしもシリーズ #相席ラウンジ",
        "static_rel_path": "/static/reels/moshimo/moshimo_ep3_women_free.mp4",
        "duration_sec": 44.4,
        "related_column_path": "/guide/free-food-reality",
        "thumb_offset_ms": 500,
        "pinned_comment": (
            "男だけの卓になった夜、ある人いますか？（いま男4人できっちり割り勘中…）\n"
            "▼ 全国63店舗のリアルタイム男女比はチャンネルトップ（@aiseki_navi）のリンク『相席ナビ』から"
        ),
        "caption": (
            "過去30日の実測データでは、JIS（ジス）梅田（63.9%）やJIS（ジス）新宿（64.0%）など人気店は女性比率6割超え。\n"
            "もし「男女完全同額」になったら、お店はどうなると思いますか？\n\n"
            "『これで平等だ』と喜んだ彼はいま、男4人できっちり割り勘中。\n"
            "女性0円は優遇ではなく、二面市場の男女バランスを保つための仕組みです。\n\n"
            "男だけの卓になった夜、ある人いますか？\n"
            "※全国63店舗のリアルタイム男女比はプロフィールの『相席ナビ』から見られます\n"
            "#もしもシリーズ #相席ラウンジ #男女比 #雑学 #相席ナビ"
        ),
    },
    {
        "ep_id": "ep4_last_train",
        "order": 4,
        "scheduled_date": "2026-11-18",
        "title": "もし金曜の夜から「終電」が消えたら？",
        "youtube_title": "もし金曜の夜から「終電」が消えたら？深夜0時半に起きる逆転現象 #もしもシリーズ #終電",
        "static_rel_path": "/static/reels/moshimo/moshimo_ep4_last_train.mp4",
        "duration_sec": 43.7,
        "related_column_path": "/guide/last-train-cliff",
        "thumb_offset_ms": 500,
        "pinned_comment": (
            "「終電なんで」に救われた夜、ありますか？（始発のホームで終電の優しさを噛み締めた人へ）\n"
            "▼ 深夜帯のリアルタイム人数波形はチャンネルトップ（@aiseki_navi）のリンク『相席ナビ』から"
        ),
        "caption": (
            "実測データを見ると、23時20分前後に店内の約3割が一斉に駅へ向かいます（終電崖）。\n"
            "もし終電が消えたら、最強の退店口実「終電なんで…」が使えなくなり、噛み合わない席から誰も立てない沈黙が訪れます。\n\n"
            "現実は、終電で帰る人と深夜0時半から合流する第2波がきれいに入れ替わっています。\n\n"
            "「終電なんで」に救われた夜、ありますか？\n"
            "※深夜帯のリアルタイム人数波形はプロフィールの『相席ナビ』から\n"
            "#もしもシリーズ #終電 #金曜の夜 #雑学 #相席ナビ"
        ),
    },
    {
        "ep_id": "ep5_crowd_paradox",
        "order": 5,
        "scheduled_date": "2026-11-19",
        "title": "もし全員が同じ「女余りの店」に向かったら？",
        "youtube_title": "もし全員が同じ「女余りの店」を見て向かったら60分後に起きる逆転 #もしもシリーズ #相席ナビ",
        "static_rel_path": "/static/reels/moshimo/moshimo_ep5_crowd_paradox.mp4",
        "duration_sec": 40.8,
        "related_column_path": "/guide/crowd-rush-paradox",
        "thumb_offset_ms": 500,
        "pinned_comment": (
            "着いたら男だらけだった店、どこでしたか？（※この動画がバズった夜については責任を負いかねます）\n"
            "▼ 60分後予測＆徒歩4分の近隣比較はチャンネルトップ（@aiseki_navi）のリンク『相席ナビ』から"
        ),
        "caption": (
            "金曜22時に「女性60%」の看板店を見て向かうと、実測ではなんと約3割（29.8%）の店が60分後に『男余り』へ逆転します。\n"
            "みんなが同じ画面を見て1店舗に集中する「群衆殺到パラドックス」です。\n\n"
            "一方、そこから徒歩4分の別ブランド店とは最大25ポイントもの差が開きます。\n"
            "※この動画がバズった夜のことは知りません。\n\n"
            "着いたら男だらけだった店、どこでしたか？\n"
            "※60分後の予測＆徒歩圏内の穴場比較はプロフィールの『相席ナビ』から\n"
            "#もしもシリーズ #相席ラウンジ #データ分析 #雑学 #相席ナビ"
        ),
    },
    {
        "ep_id": "ep6_rainy_payday",
        "order": 6,
        "scheduled_date": "2026-11-20",
        "title": "もし給料日前の「雨の夜」に街へ出たら？",
        "youtube_title": "もし給料日前の「雨の夜」に街へ出たら？いちばん出かけたくない夜が穴場だった #もしもシリーズ #雨の日 #雑学",
        "static_rel_path": "/static/reels/moshimo/moshimo_ep6_rainy_payday.mp4",
        "duration_sec": 44.9,
        "related_column_path": "/guide/rain-payday",
        "thumb_offset_ms": 500,
        "pinned_comment": (
            "雨の給料日前、家を出られた人いますか？（いちばん条件のいい夜は、いちばん出かけたくない夜でした）\n"
            "▼ 雨の夜の駅直結・地下直結ビルのリアルタイム男女比は、チャンネルトップ（@aiseki_navi）のリンク『相席ナビ』から（営業時間中は毎分更新）"
        ),
        "caption": (
            "給料日前の、雨の夜。\n"
            "9.6万件ログの検証では給料日前（15〜24日）の女性比率は62.1%まで上がり、雨天時は前髪を守りたい女性が地下直結・駅直結のビルへ集まります。\n"
            "その頃、男性陣は家で残高と天気予報を確認中。いちばん条件のいい夜は、いちばん出かけたくない夜でした。\n\n"
            "次の雨の夜、あなたの街の駅直結ビルはいま何名いるでしょうか？\n"
            "全国63店舗のリアルタイム男女比（営業時間中は毎分更新）はプロフィールの『相席ナビ』から。\n"
            "#もしもシリーズ #雨の日 #給料日前 #データ分析 #雑学 #相席ナビ"
        ),
    },
    {
        "ep_id": "ep7_dome_live",
        "order": 7,
        "scheduled_date": "2026-11-21",
        "title": "もし5万人のドーム公演が一斉に終わったら？",
        "youtube_title": "もし5万人のドームライブが一斉に終わったら？終演45分後に街で起きる混雑変化 #もしもシリーズ #ライブ #雑学",
        "static_rel_path": "/static/reels/moshimo/moshimo_ep7_dome_live.mp4",
        "duration_sec": 42.9,
        "related_column_path": "/guide/dome-live-after-surge",
        "thumb_offset_ms": 500,
        "pinned_comment": (
            "ライブ帰りの熱狂に遭遇した夜、ありますか？（この夜に効くひとことは「誰推しですか？」だけ）\n"
            "▼ 全国6大ドーム公演日程と周辺エリアの混雑波形は、チャンネルトップ（@aiseki_navi）のリンク『相席ナビ』で公開中"
        ),
        "caption": (
            "ドーム公演が終わった夜。会場まわりの居酒屋が満席になった45分後、感想を語り合いたいグループが梅田や新宿の大型ラウンジへ合流します。\n"
            "2026年11月集計のピークでは、JIS（ジス）梅田で女性206名を記録。\n\n"
            "ただし彼女たちが話したいのは、今日のセットリスト。この夜に効くひとことはひとつだけ、「誰推しですか」。\n\n"
            "全国6大ドーム日程と連動した周辺エリアのリアルタイム混雑波形は、プロフィールの『相席ナビ』から見られます。\n"
            "#もしもシリーズ #ドームライブ #梅田 #新宿 #データ分析 #相席ナビ"
        ),
    },
    {
        "ep_id": "ep8_no_change",
        "order": 8,
        "scheduled_date": "2026-11-23",
        "title": "もし相席ラウンジから「席替え」が消えたら？",
        "youtube_title": "もし相席ラウンジから「席替え」が消えたら？110分粘る人vs45分で動く人 #もしもシリーズ #コスパ #雑学",
        "static_rel_path": "/static/reels/moshimo/moshimo_ep8_no_change.mp4",
        "duration_sec": 39.6,
        "related_column_path": "/guide/cost-break-even",
        "thumb_offset_ms": 500,
        "pinned_comment": (
            "相席でいちばん長かった沈黙、教えてください（彼は相手のお仕事を3回聞いて、まだ覚えていません）\n"
            "▼ 45分で席を立ったあと歩いて行ける2軒目マップ（全国63店舗対応）は、チャンネルトップ（@aiseki_navi）のリンク『相席ナビ』から"
        ),
        "caption": (
            "席替えが消えると、噛み合わない席でも立てないまま110分。\n"
            "「お仕事、何されてるんですか？」は本日3回目です。\n\n"
            "現実の損益分岐点は、着席から45分前後。会話のピーク直後に動くのが、10分従量課金ではいちばん傷が浅い選択です。\n"
            "110分座った彼、相手のお仕事をまだ覚えていません。\n\n"
            "よく行く街で「45分で移れる2軒目」、いくつ思い浮かびますか？\n"
            "全国63店舗ぶんの徒歩圏2軒目ガイドはプロフィールの『相席ナビ』にまとめてあります。\n"
            "#もしもシリーズ #相席ラウンジ #コスパ #損益分岐点 #2軒目 #相席ナビ"
        ),
    },
    {
        "ep_id": "ep9_sunday_night",
        "order": 9,
        "scheduled_date": "2026-11-24",
        "title": "もし日曜21時半に会社員が一斉に帰ったら？",
        "youtube_title": "もし日曜21時半に会社員が一斉に帰ったら？22時から始まる逆転現象 #もしもシリーズ #日曜の夜 #雑学",
        "static_rel_path": "/static/reels/moshimo/moshimo_ep9_sunday_night.mp4",
        "duration_sec": 43.5,
        "related_column_path": "/guide/sunday-lounge-strategy",
        "thumb_offset_ms": 500,
        "pinned_comment": (
            "日曜の夜、何時に帰る派ですか？（会社員の魔法はシンデレラより2時間半早く解けます）\n"
            "▼ 日曜21:30の帰宅波と22:00からの入れ替わり波形は、チャンネルトップ（@aiseki_navi）のリンク『相席ナビ』から"
        ),
        "caption": (
            "日曜夜の平均女性比率は61.2%と高水準ながら、金曜より2時間早い「21時30分」に会社員が一斉に駅へ向かいます。\n"
            "魔法はシンデレラより2時間半早く解け、22時からは月曜休みのサービス業・アパレル層が合流。\n\n"
            "谷間の30分に入った人だけが、誰の金曜にも間に合いません。\n\n"
            "次の日曜22時、あなたの街は「帰る波」と「来る波」どちらが先に動くか。\n"
            "曜日・時間帯別の人数波形と現在状況はプロフィールの『相席ナビ』から確認できます。\n"
            "#もしもシリーズ #日曜の夜 #データ分析 #雑学 #相席ラウンジ #相席ナビ"
        ),
    },
    {
        "ep_id": "ep10_solo_night",
        "order": 10,
        "scheduled_date": "2026-11-25",
        "title": "もし夜の街に「1人参戦」だけで入ったら？",
        "youtube_title": "もし夜の街に「1人参戦」だけで入ったら？実は全国43店舗が1名OK #もしもシリーズ #ひとり飲み #出張",
        "static_rel_path": "/static/reels/moshimo/moshimo_ep10_solo_night.mp4",
        "duration_sec": 42.8,
        "related_column_path": "/guide/solo-vs-pair",
        "thumb_offset_ms": 500,
        "pinned_comment": (
            "1人で入れる店、あなたの街に何店あるか知っていますか？（今夜は彼が、既読スルーする番です）\n"
            "▼ 1名OK店舗フィルターと現在の男女比は、チャンネルトップ（@aiseki_navi）のリンク『相席ナビ』で街ごとに検索できます"
        ),
        "caption": (
            "予定が空いてふらっと1人で向かうと、一部の都心大型店は2名以上限定で門前払い。\n"
            "誘える友達がいたら、そもそも1人で来ていません。\n\n"
            "実はJIS（ジス）は新宿を除く9店、オリエンタルラウンジは24店、ASOBIBAR（アソビバー）は全10店の計43店舗が1名入店OK（シングルチャージがかかる店あり）。\n"
            "深夜に届いた友達の「ごめん寝てた」には、今夜は彼が既読スルーする番です。\n\n"
            "あなたの街の「1名OK店舗」リストと今の男女比は、プロフィールの『相席ナビ』から10秒で絞り込めます。\n"
            "#もしもシリーズ #ひとり飲み #出張 #相席ラウンジ #雑学 #相席ナビ"
        ),
    },
    {
        "ep_id": "ep11_no_read_receipt",
        "order": 11,
        "scheduled_date": "2026-11-26",
        "title": "もし日本から「既読」が消えたら？",
        "youtube_title": "もし日本から「既読」が消えたら？既読スルーが最後の優しさだった理由 #もしもシリーズ #既読スルー #雑学",
        "static_rel_path": "/static/reels/moshimo/moshimo_ep11_no_read_receipt.mp4",
        "duration_sec": 33.9,
        "related_column_path": "/guide/line-exchange-reality",
        "thumb_offset_ms": 500,
        "pinned_comment": (
            "既読スルー、した側ですか？された側ですか？（彼はいまも「読んでないだけ」と言っています）\n"
            "▼ 記憶容量の壁を越えるLINE連絡のコツと全国63店舗のリアルタイム人数は、チャンネルトップ（@aiseki_navi）のリンク『相席ナビ』から"
        ),
        "caption": (
            "既読スルーされた夜、ありますか。\n\n"
            "相席ナビの検証コラムでは、相席ラウンジで女性が1晩に3組・計6名と話すモデルケースをもとに、翌日の「昨日はありがとうございました！」が誰からなのか思い出せない記憶容量の壁を検証しました。\n"
            "つまり既読スルーは「もう待たなくていい」の合図。既読が消えたら、彼は一生待てます。\n\n"
            "今夜、あなたの街のラウンジに何名集まっているかと「既読スルー回避の検証コラム」はプロフィールの『相席ナビ』から。\n"
            "#もしもシリーズ #既読スルー #LINE交換 #相席ラウンジ #雑学 #相席ナビ"
        ),
    },
    {
        "ep_id": "ep12_no_mirror",
        "order": 12,
        "scheduled_date": "2026-11-27",
        "title": "もし日本から「鏡」が消えたら？",
        "youtube_title": "もし日本から「鏡」が消えたら？70cmの距離で起きること #もしもシリーズ #身だしなみ #雑学",
        "static_rel_path": "/static/reels/moshimo/moshimo_ep12_no_mirror.mp4",
        "duration_sec": 38.1,
        "related_column_path": "/guide/dress-code-cleanliness",
        "thumb_offset_ms": 500,
        "pinned_comment": (
            "家を出る前、最後に鏡を見るのは何分前ですか？（彼は「もともと見ていない」そうです）\n"
            "▼ 5ブランド別NGドレスコードと全国63店舗のリアルタイム状況は、チャンネルトップ（@aiseki_navi）のリンク『相席ナビ』から"
        ),
        "caption": (
            "今朝、鏡を何秒見ましたか。\n\n"
            "多くの相席ラウンジでは、テーブル幅約70cmの真上から2700K前後の暖色スポット照明が落ちるため、昼間は気にならなかった夕方のヒゲやTゾーンの皮脂を照明がきっちり拾います。\n"
            "女性の身支度は目安90分。鏡が消えていちばん困るのは男性のはず、なのですが。\n\n"
            "オリエンタルラウンジ・ag（アグ）・JIS（ジス）・ヤタコイ・ASOBIBAR（アソビバー）の5ブランド別ドレスコード比較と今夜のリアルタイム人数は、プロフィールの『相席ナビ』から。\n"
            "#もしもシリーズ #身だしなみ #清潔感 #相席ラウンジ #雑学 #相席ナビ"
        ),
    },
    {
        "ep_id": "ep13_no_smartphone",
        "order": 13,
        "scheduled_date": "2026-11-28",
        "title": "もし夜の街から「スマホ」が消えたら？",
        "youtube_title": "もし夜の街から「スマホ」が消えたら？最初の10分で起きること #もしもシリーズ #スマホ #雑学",
        "static_rel_path": "/static/reels/moshimo/moshimo_ep13_no_smartphone.mp4",
        "duration_sec": 36.9,
        "related_column_path": "/guide/first-10-minutes",
        "thumb_offset_ms": 500,
        "pinned_comment": (
            "会話が止まったとき、スマホを触る派ですか？グラスを触る派ですか？\n"
            "▼ スマホが「表・裏どちら向き」で置かれたら黄色信号か。検証コラム『相席の最初の10分』はチャンネルトップ（@aiseki_navi）のリンク『相席ナビ』内ガイドから"
        ),
        "caption": (
            "会話が止まった瞬間、何を見ていますか。\n\n"
            "相席ラウンジのボックス席は隣との距離が約40〜50cm。コラム『相席の最初の10分』では、最初の5〜10分で「もう1杯」か「席替え」かが決まる構造と、テーブル上のスマホの向きサインをまとめました。\n\n"
            "スマホが表・裏どちら向きで置かれたら黄色信号か——答えと全国63店舗のリアルタイム人数は、プロフィールの『相席ナビ』内コラムから確認できます。\n"
            "#もしもシリーズ #スマホ #会話 #相席ラウンジ #雑学 #相席ナビ"
        ),
    },
    {
        "ep_id": "ep14_no_tokyo_friday",
        "order": 14,
        "scheduled_date": "2026-11-30",
        "title": "もし東京から「金曜の夜」が消えたら？",
        "youtube_title": "もし東京から「金曜の夜」が消えたら？地方の深夜0時に起きる逆転 #もしもシリーズ #金曜の夜 #出張",
        "static_rel_path": "/static/reels/moshimo/moshimo_ep14_no_tokyo_friday.mp4",
        "duration_sec": 37.4,
        "related_column_path": "/guide/local-vs-urban",
        "thumb_offset_ms": 500,
        "pinned_comment": (
            "あなたの街の夜、本番は何時からですか？（東京から来た彼は、馬刺しが気に入って明日も20時に来るそうです）\n"
            "▼ 都心vs地方の深夜0時リアルタイム人数比較は、チャンネルトップ（@aiseki_navi）のリンク『相席ナビ』から（営業時間中は毎分更新）"
        ),
        "caption": (
            "金曜20時すぎの熊本・下通。東京の感覚でラウンジを覗くと、記録した一夜は女性8名・男性4名。「地方は流行ってないのかな」と帰りたくなります。\n\n"
            "しかし着席型51店舗・9.6万件ログの比較では、地方店は20〜22時比で深夜0〜2時に女性が121%へ増加。都心が終電で引いていく時間に、地方の夜はようやく本番です。\n\n"
            "あなたの街の深夜0時は何名動くか——全国63店舗のリアルタイム比較はプロフィールの『相席ナビ』から。\n"
            "#もしもシリーズ #金曜の夜 #地方の夜 #出張 #雑学 #相席ナビ"
        ),
    },
    {
        "ep_id": "ep15_no_live_count",
        "order": 15,
        "scheduled_date": "2026-12-01",
        "title": "もし夜の街から「店内の人数」が消えたら？",
        "youtube_title": "もし夜の街から「店内の人数」が消えたら？全国63店舗の実測で検証 #もしもシリーズ #金曜の夜 #雑学",
        "static_rel_path": "/static/reels/moshimo/moshimo_ep15_no_live_count.mp4",
        "duration_sec": 38.2,
        "related_column_path": "/guide/brand-waveform-asymmetry",
        "thumb_offset_ms": 500,
        "pinned_comment": (
            "勘で入って大外れだった店、ありますか？（彼は並んだ末に、男たちと目が合いました）\n"
            "▼ クイズ：次の金曜の夜、あなたの街でいちばん女性が多いビルはどこ？答え合わせはチャンネルトップ（@aiseki_navi）のリンク『相席ナビ』から（全国63店舗・営業時間中は毎分更新）"
        ),
        "caption": (
            "もし店内の人数が見えなくなったら、店選びはぜんぶガチャ。頼れるのは勘と評判だけなので、全員が同じ有名店に並びます。\n\n"
            "現実には、全国63店舗の人数が営業時間中は1分ごとに公開されています（累計ログ28万件超）。\n"
            "2026年11月集計ではJIS（ジス）梅田が平均女性65.6名・ピーク206名・女性比63.6%。徒歩4分の別の店と女性比率が15〜25ポイント違う夜もあります。\n\n"
            "次の金曜の夜、あなたの街でいちばん女性が多いビルはどこだと思いますか？\n"
            "勘で予想してから、プロフィールの『相席ナビ』で答え合わせしてみてください。\n"
            "#もしもシリーズ #金曜の夜 #相席ラウンジ #データ分析 #雑学 #相席ナビ"
        ),
    },
    {
        "ep_id": "ep16_no_early_bird",
        "order": 16,
        "scheduled_date": "2026-12-02",
        "title": "もし夜の街から「19時前」が消えたら？",
        "youtube_title": "もし夜の街から「19時前」が消えたら？18時一番乗りの真実 #もしもシリーズ #早割 #雑学",
        "static_rel_path": "/static/reels/moshimo/moshimo_ep16_no_early_bird.mp4",
        "duration_sec": 38.5,
        "related_column_path": "/guide/early-bird-timing",
        "thumb_offset_ms": 500,
        "pinned_comment": (
            "18時台に一番乗りして、しばらく1人で待った経験ありますか？（店員さんの丁寧さがいちばん刺さる瞬間です）\n"
            "▼ 16,417件の境界データ（金土18:50・平日19:20）＆今夜の全国63店舗リアルタイム人数は、チャンネルトップ（@aiseki_navi）のリンク『相席ナビ』から確認できます"
        ),
        "caption": (
            "「早割でお得だから」と開店直後の18時に一番乗りしたことはありますか。\n\n"
            "掲載63店のうち営業中の開店実測16,417件を集計すると、18時00分時点で女性0名だった割合は74.8%（約4回に3回）。\n"
            "女性が入り始める境目は、金土18:50・平日19:20でした。着席51店のうち32店は早割がある一方、相手が来るまで10分220〜330円の単独待機料金がかかる店があります。\n\n"
            "今夜、あなたの街はもう女性が動き始めているでしょうか？リアルタイムの人数はプロフィールの『相席ナビ』から毎分確認できます。\n"
            "#もしもシリーズ #相席ラウンジ #早割 #タイムマネジメント #雑学 #相席ナビ"
        ),
    },
    {
        "ep_id": "ep17_no_alcohol",
        "order": 17,
        "scheduled_date": "2026-12-03",
        "title": "もし夜の街から「お酒」が消えたら？",
        "youtube_title": "もし夜の街から「お酒」が消えたら？19時台と23時台のデータ差 #もしもシリーズ #ノンアル #雑学",
        "static_rel_path": "/static/reels/moshimo/moshimo_ep17_no_alcohol.mp4",
        "duration_sec": 34.6,
        "related_column_path": "/guide/non-alcohol-lounge-guide",
        "thumb_offset_ms": 500,
        "pinned_comment": (
            "相席でお酒飲む派ですか？ノンアル・烏龍茶派ですか？（シラフだと、昨日の会話まで全部覚えています）\n"
            "▼ 今夜19時台と深夜帯の男女人数は、チャンネルトップ（@aiseki_navi）のリンク『相席ナビ』で毎分確認できます"
        ),
        "caption": (
            "「お酒が弱いから相席ラウンジは無理」と思っていませんか。\n\n"
            "相席ナビの店舗平均データ（2026年11月時点の30日平均）では、19時台は女性12.2名に対して男性わずか2.9名。23時台に男性が17.3名（約6倍）へ増える前の早い時間は、落ち着いた雰囲気で過ごしやすい帯です。\n"
            "ソフトドリンクも豊富で、ノンアルでの入店ももちろんOK。効くのは度数より時間帯でした。\n\n"
            "今夜、あなたの街の19時台と23時台は何名動いているか、プロフィールの『相席ナビ』から確認できます。\n"
            "#もしもシリーズ #ノンアルコール #ウーロン茶 #相席ラウンジ #雑学 #相席ナビ"
        ),
    },
    {
        "ep_id": "ep18_no_small_lounge",
        "order": 18,
        "scheduled_date": "2026-12-04",
        "title": "もし街から「小さい相席店」が消えたら？",
        "youtube_title": "もし街から「小さい相席店」が消えたら？49店舗・6.8万件の規模別データ #もしもシリーズ #雑学",
        "static_rel_path": "/static/reels/moshimo/moshimo_ep18_no_small_lounge.mp4",
        "duration_sec": 35.7,
        "related_column_path": "/guide/large-vs-small-lounge",
        "thumb_offset_ms": 500,
        "pinned_comment": (
            "大箱と中小型、どっち派ですか？（看板の前で急に友達へ電話しても、なかなか捕まりませんよね）\n"
            "▼ あなたの街で今夜1人で入れる店舗の最新人数は、チャンネルトップ（@aiseki_navi）のリンク『相席ナビ』から"
        ),
        "caption": (
            "「大きいお店は混んでそうだから、小さめの店なら落ち着いて座れそう」と思っていませんか。\n\n"
            "掲載63店のうち稼働集計49店・68,065件を比べると、女性10名以上の確率は大型旗艦店（12店）が80.5%、中小型店（18店）は36.4%。大箱が詰まっている夜に小箱へ逃げても余白＋10名が残る確率は0.0〜4.7%（同じ梅田の別大箱では25.8%の例も）でした。\n"
            "それでも中小型18店が選ばれる理由は『全店が男性1名OK』なこと（大型12店の半数は2名必須・推奨）。\n\n"
            "あなたの街で1人で入れる店は何店ありますか？今夜の人数はプロフィールの『相席ナビ』から。\n"
            "#もしもシリーズ #ひとり飲み #大型店 #データ分析 #雑学 #相席ナビ"
        ),
    },
    {
        "ep_id": "ep19_no_wait_line",
        "order": 19,
        "scheduled_date": "2026-12-05",
        "title": "もし夜の街から「待ち列」が消えたら？",
        "youtube_title": "もし夜の街から「待ち列」が消えたら？女40・男36で待つ理由 #もしもシリーズ #雑学 #データ分析",
        "static_rel_path": "/static/reels/moshimo/moshimo_ep19_no_wait_line.mp4",
        "duration_sec": 34.6,
        "related_column_path": "/guide/even-ratio-wait-trap",
        "thumb_offset_ms": 500,
        "pinned_comment": (
            "「女性の方が多いから大丈夫」と思って入ったのに待たされた経験、ありますか？\n"
            "▼ ％ではなく『女性−男性の差』を今すぐ確認するには、チャンネルトップ（@aiseki_navi）のリンク『相席ナビ』から"
        ),
        "caption": (
            "「女40名・男36名、女性比52.6%！女性のほうが勝ってるからすぐ座れる！」と思って入って、待たされたことはありませんか。\n\n"
            "理由は単純で、40−36＝空きは4人ぶんだけ。\n"
            "全国55店舗・4,050時間ぶんの人数記録では、男女ほぼ同数（女性比50〜54.9%）だった807時間のうち37.2%が1時間後に男性優位へ反転していました。パーセントではなく引き算で『女性−男性＝＋10名以上』がひとつの目安です。\n\n"
            "今夜あなたが行きたい店、あと何名差ありますか？プロフィールの『相席ナビ』から毎分チェックできます。\n"
            "#もしもシリーズ #データ分析 #男女比 #相席ラウンジ #雑学 #相席ナビ"
        ),
    },
    {
        "ep_id": "ep20_no_second_venue",
        "order": 20,
        "scheduled_date": "2026-12-07",
        "title": "もし夜の街から「2軒目」が消えたら？",
        "youtube_title": "もし夜の街から「2軒目」が消えたら？着席45〜60分の引き際 #もしもシリーズ #2軒目 #雑学",
        "static_rel_path": "/static/reels/moshimo/moshimo_ep20_no_second_venue.mp4",
        "duration_sec": 29.3,
        "related_column_path": "/guide/second-venue",
        "thumb_offset_ms": 500,
        "pinned_comment": (
            "相席のあとの2軒目、どこ行くことが多いですか？（公園の自販機で残ってくれたら本物です）\n"
            "▼ 全63店舗ぶんの徒歩圏2軒目リストは、チャンネルトップ（@aiseki_navi）の『相席ナビ』各店ページ下部に掲載中"
        ),
        "caption": (
            "「せっかくいい空気で出たのに、2軒目を探して歩いているうちに冷めた」という経験はありませんか。\n\n"
            "着席相席ラウンジでの損益分岐点の目安は45〜60分。その瞬間に「すぐそこに行きたい店あるよ」と言えるかどうかで展開が変わります。\n"
            "相席ナビの各店舗ページ（全63店舗）下部には、徒歩圏の2軒目スポットリストと切り出しのヒントを載せています。\n\n"
            "あなたの街の定番2軒目、今すぐ浮かびますか？詳細はプロフィールの『相席ナビ』から。\n"
            "#もしもシリーズ #2軒目 #デート #相席ラウンジ #雑学 #相席ナビ"
        ),
    },
    # =========================================================================
    # Season 4 (v71): 1-Week Entertainment AB Tournament (3 Formats x 2 Episodes)
    #   - entame_skit (#21, #24): 表の笑顔 vs 心の声ダダ漏れコント
    #   - entame_rpg  (#22, #25): Lv.1〜Lv.100 夜の街モンスター偏見図鑑
    #   - entame_line (#23, #26): 翌朝LINE誤爆・送信取消ホラー
    # =========================================================================
    {
        "ep_id": "ep21_skit_inner_voice_42s",
        "order": 21,
        "scheduled_date": "2026-12-17",
        "reel_type": "entame_skit",
        "youtube_tags": ("あるある", "心の声", "コント", "相席ラウンジ", "相席ナビ", "Shorts"),
        "title": "乾杯から42秒で女子の脳内「席替えボタン」が押された瞬間",
        "youtube_title": "乾杯から42秒で女子の脳内「席替えボタン」が押された瞬間 #あるある #心の声 #相席ラウンジ",
        "static_rel_path": "/static/reels/moshimo/ep21_skit_inner_voice_42s.mp4",
        "duration_sec": 27.9,
        "related_column_path": "/guide/first-10-minutes",
        "thumb_offset_ms": 500,
        "pinned_comment": (
            "乾杯して最初の1分、相手のどこを一番見てますか？（スマホ通知と目線、意外と全部見られてます…！）\n"
            "▼ 最初の10分で差がつく会話の鉄則と全国63店のリアルタイム男女比は、チャンネルトップ（@aiseki_navi）のリンク『相席ナビ』から"
        ),
        "caption": (
            "男「手応え100点！2軒目どこ誘おっかな〜！」\n"
            "店員さん「お兄さん達、お席替えでーす！」（記録：乾杯から42秒）\n\n"
            "表の会話はあんなに笑顔だったのに、なぜ最速で席替えボタンが押されるのか。\n"
            "開始10秒のテンプレ見た目褒め・無料フードへの目線・机に置いたスマホの通知……最初の10分で起きている男女の脳内ギャップをコントで再現しました。\n\n"
            "最初の10分の立ち回り解説と、今すぐ入れる全国63店舗のリアルタイム男女比はプロフィールの『相席ナビ』からチェックできます。\n"
            "#あるある #心の声 #恋愛コント #相席ラウンジ #席替えボタン #相席ナビ"
        ),
    },
    {
        "ep_id": "ep22_rpg_lv100_men",
        "order": 22,
        "scheduled_date": "2026-12-18",
        "reel_type": "entame_rpg",
        "youtube_tags": ("偏見図鑑", "あるある", "相席ラウンジ", "相席ナビ", "Shorts"),
        "title": "金曜23時の相席ラウンジにいる男 Lv.1〜Lv.100",
        "youtube_title": "金曜23時の相席ラウンジにいる男 Lv.1〜Lv.100 #偏見図鑑 #あるある #相席ラウンジ",
        "static_rel_path": "/static/reels/moshimo/ep22_rpg_lv100_men.mp4",
        "duration_sec": 32.2,
        "related_column_path": "/guide/crowd-rush-paradox",
        "thumb_offset_ms": 500,
        "pinned_comment": (
            "あなたの周りの友達、Lv.1・Lv.40・Lv.100のどれが一番多いですか？（Lv.40「連れられてきた」勢で店内に主催者が0人になる現象…笑）\n"
            "▼ Lv.100がエレベーターに乗る前に見ている全国63店のリアルタイム男女比は、チャンネルトップ（@aiseki_navi）のリンク『相席ナビ』から"
        ),
        "caption": (
            "金曜23時の相席ラウンジに生息する男子、Lv.1からLv.100までの進化図鑑（※異論は認めます）。\n\n"
            "・Lv.1：緊張で烏龍茶を2分で完飲し「お仕事何ですか？」を3回聞く新卒マン\n"
            "・Lv.40：全員「今日友達に無理やり連れてこられた」と言うため、計算上店内に主催者が1人もいない斜に構えマン\n"
            "・Lv.100：エレベーターの風圧だけで男余りを察知し、0.2秒で徒歩4分隣の女性優位な穴場店へワープする深夜の覇王\n\n"
            "Lv.100が移動前に見ている全国63店舗のリアルタイム男女比・待ち時間予測はプロフィールの『相席ナビ』から毎分チェックできます。\n"
            "#偏見図鑑 #あるある #モンスター図鑑 #相席ラウンジ #金曜の夜 #相席ナビ"
        ),
    },
    {
        "ep_id": "ep23_line_unsend_black_jacket",
        "order": 23,
        "scheduled_date": "2026-12-19",
        "reel_type": "entame_line",
        "youtube_tags": ("LINE誤爆", "恋愛ホラー", "あるある", "相席ラウンジ", "相席ナビ", "Shorts"),
        "title": "昨日盛り上がった子から翌朝届いた「送信取消」のホラー",
        "youtube_title": "昨日盛り上がった子から翌朝届いた「送信取消」のホラー #LINE誤爆 #恋愛ホラー #相席ラウンジ",
        "static_rel_path": "/static/reels/moshimo/ep23_line_unsend_black_jacket.mp4",
        "duration_sec": 17.8,
        "related_column_path": "/guide/line-exchange-reality",
        "thumb_offset_ms": 500,
        "pinned_comment": (
            "LINEの「メッセージの送信を取り消しました」ほど心臓に悪い通知ないですよね…誤爆したこと／されたことありますか？\n"
            "▼ 翌朝『黒ジャケットの人』で終わらないLINE1通目の検証コラムは、チャンネルトップ（@aiseki_navi）のリンク『相席ナビ』から"
        ),
        "caption": (
            "昨日あんなに盛り上がった子から、翌朝10時15分に届いた1通の誤爆LINEと『送信取消』。\n\n"
            "「ゆかへ：昨日の2卓目の『黒ジャケットの人』からLINE来たんだけど、名前なんだっけ？笑」\n\n"
            "一晩で複数のテーブルと連絡先を交換した翌朝は、定型の「昨日はありがとう！」だけだと誰かわからなくなりがちです。\n"
            "翌朝スルーされないLINE1通目の作り方と、全国63店舗のリアルタイム男女比はプロフィールの『相席ナビ』で公開しています。\n"
            "#LINE誤爆 #恋愛ホラー #送信取消 #あるある #相席ラウンジ #相席ナビ"
        ),
    },
    {
        "ep_id": "ep24_skit_first_stop_counter",
        "order": 24,
        "scheduled_date": "2026-12-21",
        "reel_type": "entame_skit",
        "youtube_tags": ("心の声", "あるある", "コント", "相席ラウンジ", "相席ナビ", "Shorts"),
        "title": "「今日まだ何も食べてなくて♪」女子 vs 男子の脳内ダメージ計測",
        "youtube_title": "「今日まだ何も食べてなくて♪」女子 vs 男子の脳内ダメージ計測 #心の声 #あるある #相席ラウンジ",
        "static_rel_path": "/static/reels/moshimo/ep24_skit_first_stop_counter.mp4",
        "duration_sec": 30.7,
        "related_column_path": "/guide/free-food-reality",
        "thumb_offset_ms": 500,
        "pinned_comment": (
            "22時半の「今日まだ何も食べてなくて〜♪」、信じる派ですか？それとも脳内警報が鳴る派ですか？笑\n"
            "▼ 10分従量課金の引き際データ考察と全国63店のリアルタイム男女比は、チャンネルトップ（@aiseki_navi）のリンク『相席ナビ』から"
        ),
        "caption": (
            "金曜22時30分。\n"
            "女「今日まだ何も食べてなくてぇ♪ パフェも頼んでいいですかぁ？」\n"
            "男（表）「いいよいいよ！好きなだけ頼みなよ！」\n"
            "男（脳内）「22時半まで飲まず食わずなわけあるか！！メニュー表としか目が合ってない！！」\n\n"
            "10分単位の従量課金ラウンジでは、会話のテンポが合わないテーブルでの引き際と移動先の見極め方で満足度が変わります。\n"
            "引き際の見極めコラムと、今すぐ入れる近隣店舗のリアルタイム男女比はプロフィールの『相席ナビ』から。\n"
            "#心の声 #あるある #恋愛コント #相席ラウンジ #脳内ダメージ計測 #相席ナビ"
        ),
    },
    {
        "ep_id": "ep25_rpg_lv100_women",
        "order": 25,
        "scheduled_date": "2026-12-22",
        "reel_type": "entame_rpg",
        "youtube_tags": ("偏見図鑑", "推し活", "女子会", "相席ラウンジ", "相席ナビ", "Shorts"),
        "title": "金曜23時の相席ラウンジにいる女子 Lv.1〜Lv.100",
        "youtube_title": "金曜23時の相席ラウンジにいる女子 Lv.1〜Lv.100 #偏見図鑑 #推し活 #相席ラウンジ",
        "static_rel_path": "/static/reels/moshimo/ep25_rpg_lv100_women.mp4",
        "duration_sec": 36.9,
        "related_column_path": "/for-women",
        "thumb_offset_ms": 500,
        "pinned_comment": (
            "一緒に行く友達と自分、Lv.1・Lv.45（ドーム帰り推し活勢）・Lv.100のどれですか？（推し活帰りの人に「誰推しですか？」は本当に一番盛り上がります！）\n"
            "▼ 女子ペアがいまスムーズに入りやすい店舗一覧は、チャンネルトップ（@aiseki_navi）のリンク『相席ナビ』から"
        ),
        "caption": (
            "金曜23時の相席ラウンジにいる女子ペア、Lv.1からLv.100までの進化図鑑！\n\n"
            "・Lv.1：無料パフェの値段に遠慮してサラダだけ頼み、全員にフルネームで敬語を使う初来店ペア\n"
            "・Lv.45：ドームライブ終演後に余韻たっぷりで合流し、推しの話で盛り上がる推し活勢（※「誰推しですか？」と聞くと盛り上がります）\n"
            "・Lv.100：店に着く前の電車内で男性先行の店舗をチェックし、混雑を避けてスマートに合流する常連ペア\n\n"
            "女性向けの安心ガイドと、いま男性先行でスムーズに入りやすい店舗ボードはプロフィールの『相席ナビ』からすぐ見られます。\n"
            "#偏見図鑑 #女子会 #推し活 #あるある #モンスター図鑑 #相席ラウンジ #相席ナビ"
        ),
    },
    {
        "ep_id": "ep26_line_three_thanks_panic",
        "order": 26,
        "scheduled_date": "2026-12-23",
        "reel_type": "entame_line",
        "youtube_tags": ("LINEあるある", "恋愛ホラー", "あるある", "相席ラウンジ", "相席ナビ", "Shorts"),
        "title": "特徴メモを忘れた翌朝、「昨日はありがとう！」3通同時着弾の悲劇",
        "youtube_title": "特徴メモを忘れた翌朝「昨日はありがとう！」3通同時着弾の悲劇 #LINEあるある #恋愛 #相席ラウンジ",
        "static_rel_path": "/static/reels/moshimo/ep26_line_three_thanks_panic.mp4",
        "duration_sec": 18.9,
        "related_column_path": "/guide/line-exchange-reality",
        "thumb_offset_ms": 500,
        "pinned_comment": (
            "翌朝LINEを開いたらアイコンが全員『後ろ姿』で誰が誰かわからなくなった経験、ありますか？笑\n"
            "▼ 交換直後の3秒メモ術と既読スルー回避コラムは、チャンネルトップ（@aiseki_navi）のリンク『相席ナビ』から"
        ),
        "caption": (
            "交換した瞬間に特徴をメモしなかった男を襲う、翌朝10時の『3択デスゲーム』。\n\n"
            "未読3件：『M』『ゆい』『Rina』（※アイコンは全員カフェかディズニーの後ろ姿）。\n"
            "1/3の賭けで「昨日話してた犬カフェ一緒に行こうよ！」と返信した瞬間——\n"
            "「……え？ 私、重度の犬アレルギーって昨日30分話さなかったっけ？それ何卓目の子の話？笑」\n\n"
            "交換したら店を出る前にLINEの表示名へ特徴をメモするのが鉄則です。連絡先交換後のリアル検証コラムと全国63店舗の現在人数はプロフィールの『相席ナビ』から。\n"
            "#LINEあるある #恋愛ホラー #3択デスゲーム #3通同時着弾 #相席ラウンジ #相席ナビ"
        ),
    },
)

_EPISODE_MAP = {ep["ep_id"]: ep for ep in MOSHIMO_EPISODES}


def _normalize_now_jst(now_jst: datetime.datetime = None) -> datetime.datetime:
    if now_jst is None:
        return datetime.datetime.now(_JST)
    if now_jst.tzinfo is None:
        return now_jst.replace(tzinfo=_JST)
    return now_jst.astimezone(_JST)


def _business_dt(now_jst: datetime.datetime = None) -> datetime.datetime:
    return _normalize_now_jst(now_jst) - datetime.timedelta(hours=7)


def _next_weekday_after(date_str: str) -> str:
    """Return the next `Mon–Sat` (6x/week, skipping Sunday rest day) `YYYY-MM-DD` strictly after `date_str`."""
    try:
        d = datetime.date.fromisoformat(str(date_str or "").strip()[:10])
    except Exception:
        d = datetime.datetime.now(_JST).date()
    d = d + datetime.timedelta(days=1)
    while d.weekday() == 6:  # Skip Sun (6) rest day
        d = d + datetime.timedelta(days=1)
    return d.isoformat()


def _load_custom_episodes(allow_blocking: bool = False) -> list:
    raw = job_state.get_value(MOSHIMO_CUSTOM_EPISODES_KEY, allow_blocking=allow_blocking)
    if not raw:
        return []
    try:
        parsed = json.loads(raw)
        if isinstance(parsed, list):
            return [x for x in parsed if isinstance(x, dict) and x.get("ep_id") and x.get("static_rel_path")]
    except Exception:
        pass
    return []


def get_all_moshimo_episodes(allow_blocking: bool = False) -> list:
    """Combine built-in episodes (`#1..#15`) with any validated custom episodes added via `job_state`."""
    import re as _re
    _valid_rel_re = _re.compile(r"^/static/reels/moshimo/[A-Za-z0-9_.-]+\.mp4$")
    out = [dict(ep) for ep in MOSHIMO_EPISODES]
    seen = {ep["ep_id"] for ep in out}
    last_date = out[-1]["scheduled_date"] if out else "2026-12-01"
    next_order = len(out) + 1
    for c_ep in _load_custom_episodes(allow_blocking=allow_blocking):
        try:
            eid = str(c_ep.get("ep_id") or "").strip()
            rel_p = str(c_ep.get("static_rel_path") or "").strip()
            if not eid or eid in seen or not _valid_rel_re.match(rel_p):
                continue
            sched = str(c_ep.get("scheduled_date") or "").strip()[:10]
            try:
                datetime.date.fromisoformat(sched)
            except Exception:
                sched = _next_weekday_after(last_date)
            order_val = int(c_ep.get("order") or next_order)
            dur_raw = c_ep.get("duration_sec")
            dur_val = float(dur_raw) if dur_raw is not None and str(dur_raw).strip() != "" else None
            thumb_val = int(c_ep.get("thumb_offset_ms") or 500)
        except (TypeError, ValueError):
            continue
        seen.add(eid)
        last_date = max(last_date, sched)
        item = {
            "ep_id": eid,
            "order": order_val,
            "scheduled_date": sched,
            "title": str(c_ep.get("title") or eid),
            "youtube_title": str(c_ep.get("youtube_title") or f"{c_ep.get('title') or eid} #もしもシリーズ #雑学"),
            "static_rel_path": rel_p,
            "duration_sec": dur_val,
            "related_column_path": str(c_ep.get("related_column_path") or "/columns"),
            "thumb_offset_ms": thumb_val,
            "reel_type": str(c_ep.get("reel_type") or "moshimo_3d"),
            "pinned_comment": str(c_ep.get("pinned_comment") or ""),
            "caption": str(c_ep.get("caption") or ""),
        }
        out.append(item)
        next_order += 1
    return out


def build_youtube_shorts_description(ep: dict) -> str:
    """Build ready-to-paste YouTube Shorts description with clean `@aiseki_navi` channel-top CTA (no duplicate IG-profile wording)."""
    base_cap = str(ep.get("caption") or "").strip()
    col_path = str(ep.get("related_column_path") or "").strip()
    cleaned_lines = []
    for ln in base_cap.splitlines():
        if "プロフィールの『相席ナビ』" in ln:
            # Replace IG-only profile pointer with YouTube channel-top pointer so no duplicate/conflicting CTA appears
            ln = ln.replace("プロフィールの『相席ナビ』", "チャンネルトップ（@aiseki_navi）のリンク『相席ナビ』")
        cleaned_lines.append(ln)
    yt_cap = "\n".join(cleaned_lines).strip()
    lines = [yt_cap]
    if "@aiseki_navi" not in yt_cap:
        lines.extend([
            "",
            "▼ 全国63店舗のリアルタイム男女比・待ち時間予測（営業時間中は毎分更新）はチャンネルトップ（@aiseki_navi）のリンク『相席ナビ』から",
        ])
    if col_path and col_path.startswith("/"):
        lines.append(f"（データ検証コラム：相席ナビ内 {col_path} ）")
    return "\n".join(lines).strip()


def build_youtube_shorts_pinned_comment(ep: dict) -> str:
    """Build ready-to-paste YouTube Shorts pinned comment (Fable 5.2 engagement prompt + bio link)."""
    pinned = str(ep.get("pinned_comment") or "").strip()
    if pinned:
        return pinned
    return (
        "▼ 全国63店舗のリアルタイム男女比・待ち時間予測はチャンネルトップ（@aiseki_navi）のリンク『相席ナビ』から見られます"
    )


def resolve_episode_local_path(ep: dict) -> str:
    rel = str((ep or {}).get("static_rel_path") or "").lstrip("/")
    allowed_root = os.path.realpath(os.path.join(_REPO_DIR, "static", "reels", "moshimo"))
    cand = os.path.realpath(os.path.join(_REPO_DIR, rel))
    if not (cand.startswith(allowed_root + os.sep) and cand.lower().endswith(".mp4")):
        return os.path.join(allowed_root, "__invalid_path__.mp4")
    return cand


def is_moshimo_queue_enabled(allow_blocking: bool = False) -> bool:
    raw = job_state.get_value(MOSHIMO_QUEUE_ENABLED_KEY, allow_blocking=allow_blocking)
    if raw is not None and str(raw).strip() != "":
        return str(raw).strip().lower() in ("1", "true", "on", "yes")
    env_raw = (os.environ.get("MOSHIMO_REEL_QUEUE_ENABLED") or "1").strip().lower()
    return env_raw in ("1", "true", "on", "yes")


def set_moshimo_queue_enabled(enabled: bool) -> bool:
    val = bool(enabled)
    job_state.set_value(MOSHIMO_QUEUE_ENABLED_KEY, "1" if val else "0")
    return val


def is_evergreen_recycle_enabled(allow_blocking: bool = False) -> bool:
    raw = job_state.get_value(MOSHIMO_EVERGREEN_CYCLE_KEY, allow_blocking=allow_blocking)
    if raw is not None and str(raw).strip() != "":
        return str(raw).strip().lower() in ("1", "true", "on", "yes")
    env_raw = (os.environ.get("MOSHIMO_EVERGREEN_RECYCLE_DEFAULT") or "1").strip().lower()
    return env_raw in ("1", "true", "on", "yes")


def set_evergreen_recycle_enabled(enabled: bool) -> bool:
    val = bool(enabled)
    job_state.set_value(MOSHIMO_EVERGREEN_CYCLE_KEY, "1" if val else "0")
    return val


def is_live_reel_fallback_enabled(allow_blocking: bool = False) -> bool:
    """OFF by default (Moshimo-only Reels mode) so 3s-drop live-headcount Reels never dilute IG Reels metrics."""
    raw = job_state.get_value(MOSHIMO_LIVE_FALLBACK_KEY, allow_blocking=allow_blocking)
    if raw is not None and str(raw).strip() != "":
        return str(raw).strip().lower() in ("1", "true", "on", "yes")
    env_raw = (os.environ.get("MOSHIMO_LIVE_REEL_FALLBACK_DEFAULT") or "0").strip().lower()
    return env_raw in ("1", "true", "on", "yes")


def set_live_reel_fallback_enabled(enabled: bool) -> bool:
    val = bool(enabled)
    job_state.set_value(MOSHIMO_LIVE_FALLBACK_KEY, "1" if val else "0")
    return val


def is_episode_posted(ep_id: str) -> bool:
    return job_state.is_done(f"{MOSHIMO_EPISODE_DONE_PREFIX}{ep_id}")


def get_episode_last_posted_ts(ep_id: str, allow_blocking: bool = False) -> str:
    return str(job_state.get_value(f"{MOSHIMO_EPISODE_LAST_TS_PREFIX}{ep_id}", allow_blocking=allow_blocking) or "").strip()


def has_moshimo_posted_on_biz_date(biz_date: str) -> bool:
    return job_state.is_done(f"{MOSHIMO_DATE_POSTED_PREFIX}{biz_date}")


def get_episode_by_id(ep_id: str) -> dict:
    key = (ep_id or "").strip()
    all_eps = get_all_moshimo_episodes(allow_blocking=False)
    for ep in all_eps:
        if ep["ep_id"] == key:
            return dict(ep)
    for ep in all_eps:
        if key in (str(ep["order"]), f"ep{ep['order']}"):
            return dict(ep)
    return None


def get_moshimo_queue_status(now_jst: datetime.datetime = None, allow_blocking: bool = False) -> dict:
    now_jst = _normalize_now_jst(now_jst)
    biz_dt = _business_dt(now_jst)
    biz_date = biz_dt.strftime("%Y-%m-%d")
    all_eps = get_all_moshimo_episodes(allow_blocking=allow_blocking)
    items = []
    unposted_count = 0
    posted_count = 0
    yt_posted_count = 0
    latest_posted_ts = ""
    next_ep_summary = None

    yt_auto_status = {}
    try:
        import youtube_poster
        yt_auto_status = youtube_poster.get_youtube_auto_post_status(allow_blocking=allow_blocking)
    except Exception:
        yt_auto_status = {}

    for ep in all_eps:
        posted = is_episode_posted(ep["ep_id"])
        last_ts = get_episode_last_posted_ts(ep["ep_id"], allow_blocking=allow_blocking)
        if last_ts and last_ts > latest_posted_ts:
            latest_posted_ts = last_ts
        yt_done, yt_vid, yt_ts = False, "", ""
        yt_comm_done, yt_comm_id = False, ""
        try:
            import youtube_poster
            yt_done, yt_vid, yt_ts = youtube_poster.find_synced_youtube_video_for_episode(ep, allow_blocking=allow_blocking)
            yt_comm_done, yt_comm_id, _ = youtube_poster.is_episode_youtube_commented(ep["ep_id"], allow_blocking=allow_blocking)
        except Exception:
            yt_done, yt_vid, yt_ts = False, "", ""
            yt_comm_done, yt_comm_id = False, ""
        if yt_done:
            yt_posted_count += 1
        local_path = resolve_episode_local_path(ep)
        file_exists = os.path.isfile(local_path)
        file_bytes = os.path.getsize(local_path) if file_exists else 0
        yt_title = str(ep.get("youtube_title") or f"{ep['title']} #もしもシリーズ #雑学")
        yt_desc = build_youtube_shorts_description(ep)
        yt_pinned = build_youtube_shorts_pinned_comment(ep)
        entry = {
            "ep_id": ep["ep_id"],
            "order": ep["order"],
            "scheduled_date": ep["scheduled_date"],
            "reel_type": str(ep.get("reel_type") or "moshimo_3d"),
            "title": ep["title"],
            "youtube_title": yt_title,
            "youtube_description": yt_desc,
            "youtube_pinned_comment": yt_pinned,
            "caption": ep["caption"],
            "duration_sec": float(ep["duration_sec"]) if ep.get("duration_sec") is not None else None,
            "related_column_path": str(ep.get("related_column_path") or "/columns"),
            "static_rel_path": ep["static_rel_path"],
            "video_url": f"{instagram_poster.SITE_URL}{ep['static_rel_path']}?v={ep['ep_id']}",
            "posted": posted,
            "last_posted_at": last_ts,
            "yt_posted": yt_done,
            "yt_video_id": yt_vid,
            "yt_shorts_url": f"https://www.youtube.com/shorts/{yt_vid}" if yt_vid else "",
            "yt_last_posted_at": yt_ts,
            "yt_commented": yt_comm_done,
            "yt_comment_id": yt_comm_id,
            "file_exists": file_exists,
            "file_size_mb": round(file_bytes / (1024 * 1024), 2) if file_bytes else 0.0,
        }
        if posted:
            posted_count += 1
        else:
            unposted_count += 1
            if next_ep_summary is None and file_exists:
                next_ep_summary = entry
        items.append(entry)

    due = select_due_moshimo_episode(now_jst=now_jst)
    evergreen_on = is_evergreen_recycle_enabled(allow_blocking=allow_blocking)
    live_fallback_on = is_live_reel_fallback_enabled(allow_blocking=allow_blocking)
    return {
        "enabled": is_moshimo_queue_enabled(allow_blocking=allow_blocking),
        "evergreen_recycle": evergreen_on,
        "live_reel_fallback": live_fallback_on,
        "schedule_cadence": "mon_sat_6x",
        "biz_date": biz_date,
        "posted_today": has_moshimo_posted_on_biz_date(biz_date),
        "total_episodes": len(all_eps),
        "posted_count": posted_count,
        "youtube_posted_count": yt_posted_count,
        "youtube_auto_post": yt_auto_status,
        "remaining_episodes": unposted_count,
        "remaining_count": unposted_count,
        "last_posted_at": latest_posted_ts,
        "runway_low": unposted_count <= 2,
        "due_today": due["ep_id"] if due else None,
        "next_episode": next_ep_summary,
        "youtube_bio_url": f"{instagram_poster.SITE_URL}/?s=short_bio",
        "instagram_bio_url": f"{instagram_poster.SITE_URL}/?s=ig_bio",
        "episodes": items,
    }


def any_unposted_moshimo_episodes() -> bool:
    for ep in get_all_moshimo_episodes(allow_blocking=False):
        if not is_episode_posted(ep["ep_id"]) and os.path.isfile(resolve_episode_local_path(ep)):
            return True
    return False


def _select_evergreen_recycle_episode(biz_dt: datetime.datetime) -> dict:
    """
    When all queued episodes have been posted at least once and `evergreen_recycle` is ON,
    select the oldest-aired episode on `Tue` (`weekday == 1`) or `Thu` (`weekday == 3`)
    provided `>= EVERGREEN_COOLDOWN_DAYS` (`21` days) have elapsed since its last post.
    """
    if biz_dt.weekday() not in (1, 3):
        return None
    biz_date_obj = biz_dt.date()
    candidates = []
    for ep in get_all_moshimo_episodes(allow_blocking=False):
        if not os.path.isfile(resolve_episode_local_path(ep)):
            continue
        last_ts = get_episode_last_posted_ts(ep["ep_id"], allow_blocking=False)
        ref_date_str = (last_ts[:10] if len(last_ts) >= 10 else ep.get("scheduled_date") or "")
        try:
            ref_date = datetime.date.fromisoformat(ref_date_str)
        except Exception:
            continue
        age_days = (biz_date_obj - ref_date).days
        if age_days >= EVERGREEN_COOLDOWN_DAYS:
            candidates.append((ref_date, ep["order"], ep))
    if not candidates:
        return None
    candidates.sort(key=lambda t: (t[0], t[1]))
    chosen = dict(candidates[0][2])
    chosen["is_evergreen_recycle"] = True
    return chosen


def select_due_moshimo_episode(now_jst: datetime.datetime = None) -> dict:
    """
    Return the Moshimo episode that should publish on `biz_date`'s `20:00` JST slot, or `None`:
      1. Never publish more than 1 Moshimo episode on the same `biz_date`.
      2. Exact match (`scheduled_date == biz_date`) wins immediately.
      3. Catch-up fallback: if an earlier episode (`scheduled_date < biz_date`) was missed due to a
         transient outage, catch it up on `Mon–Sat` (`weekday in 0..5`), skipping Sunday rest days (`weekday == 6`).
      4. Evergreen Recycle: once all episodes have aired and `evergreen_recycle` is enabled,
         re-air eligible episodes (`>= 21d` since last post) on `Tue/Thu`.
    """
    biz_dt = _business_dt(now_jst)
    biz_date = biz_dt.strftime("%Y-%m-%d")
    biz_weekday = biz_dt.weekday()

    if has_moshimo_posted_on_biz_date(biz_date):
        return None

    all_eps = get_all_moshimo_episodes(allow_blocking=False)

    # 1. Exact scheduled date match
    for ep in all_eps:
        if ep["scheduled_date"] == biz_date and not is_episode_posted(ep["ep_id"]):
            if os.path.isfile(resolve_episode_local_path(ep)):
                return dict(ep)

    # 2. Overdue catch-up on Mon–Sat (never on Sunday rest day)
    if biz_weekday in (0, 1, 2, 3, 4, 5):
        for ep in all_eps:
            if ep["scheduled_date"] < biz_date and not is_episode_posted(ep["ep_id"]):
                if os.path.isfile(resolve_episode_local_path(ep)):
                    return dict(ep)

    # 3. Post-campaign Evergreen Recycle on Tue/Thu when enabled
    if not any_unposted_moshimo_episodes() and is_evergreen_recycle_enabled(allow_blocking=False):
        recycled = _select_evergreen_recycle_episode(biz_dt)
        if recycled is not None:
            return recycled

    return None


def publish_moshimo_episode_to_instagram(
    ep_id: str = None,
    slot_label: str = "20:00",
    share_to_feed: bool = True,
    custom_caption: str = "",
    force: bool = False,
    allow_recycle: bool = False,
    now_jst: datetime.datetime = None,
) -> dict:
    """
    Publish a specific (or next due) 3D Voxel Moshimo episode via Instagram Graph API,
    record delivery + Insights Loop metadata (`reel_type="moshimo_3d"`), and mark completion.
    """
    if not instagram_poster._ig_post_lock.acquire(blocking=False):
        return {"status": "skipped", "ok": False, "skipped": True, "reason": "already_running"}

    try:
        now_jst = _normalize_now_jst(now_jst)
        biz_date = _business_dt(now_jst).strftime("%Y-%m-%d")
        slot_dedup_key = f"ig_reel_slot:{biz_date}_{slot_label}"

        if not force:
            if not instagram_poster.is_reel_auto_schedule_enabled(allow_blocking=False):
                return {"status": "skipped", "ok": False, "reason": "Reel auto-schedule is disabled"}
            if not is_moshimo_queue_enabled(allow_blocking=False):
                return {"status": "skipped", "ok": False, "reason": "Moshimo Reel queue is disabled"}
            if job_state.is_done(slot_dedup_key):
                return {"status": "skipped", "ok": False, "reason": "Already posted scheduled Reel for this slot"}
            in_cd, cd_reason = instagram_poster.check_ig_auto_post_cooldown(min_interval_minutes=95, now_jst=now_jst)
            if in_cd:
                logging.info(f"[moshimo_reel_queue] Deferring Moshimo IG Reel ({slot_label}): {cd_reason}")
                return {"status": "skipped", "ok": False, "reason": cd_reason}

        if ep_id:
            ep = get_episode_by_id(ep_id)
        else:
            ep = select_due_moshimo_episode(now_jst=now_jst)
            if ep is None and force:
                for cand in get_all_moshimo_episodes(allow_blocking=False):
                    if not is_episode_posted(cand["ep_id"]) and os.path.isfile(resolve_episode_local_path(cand)):
                        ep = dict(cand)
                        break

        if not ep:
            return {"status": "skipped", "ok": False, "reason": "No matching or due Moshimo episode found"}

        resolved_ep_id = ep["ep_id"]
        is_recycle = bool(allow_recycle or ep.get("is_evergreen_recycle"))
        ep_done_key = f"{MOSHIMO_EPISODE_DONE_PREFIX}{resolved_ep_id}"
        if not force and not is_recycle and job_state.is_done(ep_done_key):
            return {
                "status": "skipped",
                "ok": False,
                "reason": f"Moshimo episode '{resolved_ep_id}' was already posted",
                "ep_id": resolved_ep_id,
            }

        local_path = resolve_episode_local_path(ep)
        if not os.path.isfile(local_path):
            err_detail = f"Moshimo MP4 file missing on disk: {ep['static_rel_path']}"
            logging.error(f"[moshimo_reel_queue] {err_detail}")
            return {"status": "error", "ok": False, "detail": err_detail, "ep_id": resolved_ep_id}

        raw_cap = (custom_caption or ep["caption"] or "").strip()
        caption = reel_generator.enforce_brand_rule(raw_cap)

        # Fail-closed Shorts Studio v2 Release Gate (checks status=='release_ok', MP4 SHA-256, Copy SHA-256, G2/G3/G6)
        import shorts_release_gate
        if shorts_release_gate.is_release_gate_enforced():
            try:
                gate_obj = shorts_release_gate.load_release_gate()
                allowed, gate_reason = shorts_release_gate.evaluate_candidate_release(
                    ep,
                    gate=gate_obj,
                    mp4_path=local_path,
                    title_override=str(ep.get("youtube_title") or ep.get("title") or ""),
                    caption_override=caption if custom_caption else str(ep.get("caption") or ""),
                    pinned_override=str(ep.get("pinned_comment") or ""),
                )
            except shorts_release_gate.ReleaseGateError as gate_exc:
                allowed = False
                gate_reason = str(gate_exc)
            if not allowed:
                logging.warning(f"[moshimo_reel_queue] Blocked IG Reel '{resolved_ep_id}' by release gate: {gate_reason}")
                return {
                    "status": "skipped",
                    "ok": False,
                    "skipped": True,
                    "quarantined": True,
                    "reason": f"Blocked by shorts_release_gate: {gate_reason}",
                    "ep_id": resolved_ep_id,
                }

        instagram_poster.refresh_ig_token_if_needed(force=False)
        video_url = f"{instagram_poster.SITE_URL}{ep['static_rel_path']}?v={resolved_ep_id}"
        thumb_ms = int(ep.get("thumb_offset_ms", 500))
        eff_share_feed = bool(share_to_feed)
        style_tag = f"moshimo_{resolved_ep_id}"
        ep_reel_type = str(ep.get("reel_type") or "moshimo_3d")

        res = instagram_poster.post_reel_to_instagram(
            video_url,
            caption,
            share_to_feed=eff_share_feed,
            thumb_offset_ms=thumb_ms,
        )
        res["caption"] = caption
        res["video_url"] = video_url
        res["ep_id"] = resolved_ep_id
        res["title"] = ep["title"]
        res["reel_type"] = style_tag
        res["share_to_feed"] = eff_share_feed
        res["is_evergreen_recycle"] = is_recycle
        res.setdefault("ok", res.get("status") == "success")

        try:
            import sns_editorial
            if res.get("status") == "success":
                sns_editorial.record_sns_delivery_status(
                    "instagram",
                    "success",
                    slot_label=slot_label,
                    post_id=res.get("id") or "",
                    now_jst=now_jst,
                )
                try:
                    import sns_insights_loop
                    sns_insights_loop.register_published_post(
                        channel="reels",
                        post_id=str(res.get("id") or ""),
                        text=caption,
                        style=style_tag,
                        reel_type=ep_reel_type,
                        slot_label=slot_label,
                        s_param=style_tag,
                        now_jst=now_jst,
                    )
                except Exception:
                    pass
                sns_editorial.persist_editorial_session_record("instagram", {
                    "post_id": str(res.get("id") or ""),
                    "timestamp": now_jst.strftime("%Y-%m-%d %H:%M:%S"),
                    "slot_label": slot_label,
                    "selected_style": style_tag,
                    "reel_type": ep_reel_type,
                    "selected_text": caption,
                })
            else:
                sns_editorial.record_sns_delivery_status(
                    "instagram",
                    res.get("status") or "error",
                    slot_label=slot_label,
                    detail=res.get("detail") or res.get("reason") or "",
                    now_jst=now_jst,
                )
        except Exception:
            pass

        if res.get("status") == "success":
            job_state.mark_done(ep_done_key)
            job_state.mark_done(f"{MOSHIMO_DATE_POSTED_PREFIX}{biz_date}")
            job_state.set_value(
                f"{MOSHIMO_EPISODE_LAST_TS_PREFIX}{resolved_ep_id}",
                now_jst.strftime("%Y-%m-%d %H:%M:%S"),
            )
            if not force:
                job_state.mark_done(slot_dedup_key)
            instagram_poster.record_ig_auto_post_timestamp(
                now_jst,
                is_feed=eff_share_feed,
                reel_type=style_tag if eff_share_feed else "",
            )
            logging.info(
                f"[moshimo_reel_queue] Published Moshimo Reel '{resolved_ep_id}' ({ep['title']}) -> post_id={res.get('id')}"
            )
        return res
    finally:
        instagram_poster._ig_post_lock.release()


def dispatch_scheduled_ig_reel(
    stores: list,
    slot_label: str = "20:00",
    is_seed: bool = False,
    now_jst: datetime.datetime = None,
) -> dict:
    """
    Unified scheduled Instagram Reel dispatcher called by `worker.py` and `app.py`:
      - Prioritizes due Moshimo episodes at `20:00` JST (`Mon–Sat`, 6x/week).
      - Preserves Sunday as an algorithm rest day during active campaigns.
      - Runs in Moshimo-only Reels mode by default (`live_reel_fallback=False`), skipping
        automatic live-headcount Reels (including the `22:50` slot) to protect Reels retention
        and profile grid quality. Manual live-Reel endpoints remain available.
      - When `live_reel_fallback` is explicitly enabled, falls back to `publish_live_reel_to_instagram`
        on open slots not covered by Moshimo episodes.
    """
    now_jst = _normalize_now_jst(now_jst)
    biz_dt = _business_dt(now_jst)
    biz_date = biz_dt.strftime("%Y-%m-%d")
    biz_weekday = biz_dt.weekday()

    queue_on = is_moshimo_queue_enabled(allow_blocking=False)
    live_fallback_on = is_live_reel_fallback_enabled(allow_blocking=False)
    has_remaining = any_unposted_moshimo_episodes() if queue_on else False
    is_late_slot = instagram_poster._is_late_night_reel_slot(slot_label)

    # 1. Anti-cannibalization & Moshimo-only guard on 22:50 late-night slot
    if is_late_slot:
        if has_moshimo_posted_on_biz_date(biz_date):
            reason = f"Suppressed {slot_label} auto-reel because Moshimo Reel already posted on {biz_date}"
            logging.info(f"[moshimo_reel_queue] {reason}")
            return {"status": "skipped", "ok": False, "skipped": True, "reason": reason}
        if not live_fallback_on:
            reason = f"Skipped {slot_label} live-headcount auto-reel (Moshimo-only Reels mode)"
            logging.info(f"[moshimo_reel_queue] {reason}")
            return {"status": "skipped", "ok": False, "skipped": True, "reason": reason}
        if queue_on and has_remaining and biz_weekday in (0, 1, 2, 3, 4, 6):
            reason = f"Suppressed {slot_label} auto-reel during active Moshimo 6x/week campaign"
            logging.info(f"[moshimo_reel_queue] {reason}")
            return {"status": "skipped", "ok": False, "skipped": True, "reason": reason}

    # 2. Primary 20:00 slot Moshimo dispatch (Mon–Sat 6x/week + Tue/Thu Evergreen recycle)
    if not is_late_slot and queue_on:
        due_ep = select_due_moshimo_episode(now_jst=now_jst)
        if due_ep is not None:
            return publish_moshimo_episode_to_instagram(
                ep_id=due_ep["ep_id"],
                slot_label=slot_label,
                share_to_feed=True,
                force=False,
                allow_recycle=bool(due_ep.get("is_evergreen_recycle")),
                now_jst=now_jst,
            )
        if has_remaining and biz_weekday == 6:
            reason = "Sunday rest day during active Moshimo 6x/week campaign"
            logging.info(f"[moshimo_reel_queue] {reason}")
            return {"status": "skipped", "ok": False, "skipped": True, "reason": reason}

    # 3. Optional live-headcount Reel fallback (OFF by default in Moshimo-only Reels mode)
    if not live_fallback_on:
        reason = "Skipped live-headcount auto-reel fallback (Moshimo-only Reels mode)"
        logging.info(f"[moshimo_reel_queue] {reason}")
        return {"status": "skipped", "ok": False, "skipped": True, "reason": reason}
    if not stores or is_seed:
        return {"status": "skipped", "ok": False, "skipped": True, "reason": "No visible non-seed live stores"}
    return instagram_poster.publish_live_reel_to_instagram(
        stores,
        reel_type="auto",
        slot_label=slot_label,
        force=False,
        now_jst=now_jst,
    )
