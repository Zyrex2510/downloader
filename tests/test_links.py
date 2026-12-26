from links import cover_of_link, links_in, playlist_of, site_of, site_of_link

from . import TestCase

ZOO = "https://www.youtube.com/watch?v=jNQXAC9IVRw"
REEL = "https://www.instagram.com/reel/CDUMkliABpa/"


class Links(TestCase):
    def test_every_way_to_share_a_video_gives_the_same_address(self):
        for link in (
            "https://www.youtube.com/watch?v=jNQXAC9IVRw", "http://youtube.com/watch?v=jNQXAC9IVRw&t=5s",
            "https://youtu.be/jNQXAC9IVRw?si=abcDEF", "https://m.youtube.com/watch?feature=share&v=jNQXAC9IVRw",
            "https://www.youtube.com/shorts/jNQXAC9IVRw?feature=share", "https://www.youtube.com/live/jNQXAC9IVRw",
            "https://music.youtube.com/watch?v=jNQXAC9IVRw", "https://www.youtube.com/embed/jNQXAC9IVRw",
            "youtu.be/jNQXAC9IVRw", "www.youtube.com/watch?v=jNQXAC9IVRw",
        ):
            self.assertEqual(links_in(link), [ZOO], link)
        for link in (
            "https://www.instagram.com/reel/CDUMkliABpa/?igsh=MTc4", "https://www.instagram.com/reels/CDUMkliABpa/",
            "https://instagram.com/somebody/reel/CDUMkliABpa", "instagram.com/reel/CDUMkliABpa/",
        ):
            self.assertEqual(links_in(link), [REEL], link)

    def test_finds_links_inside_other_text(self):
        self.assertEqual(links_in("Look at this! https://youtu.be/jNQXAC9IVRw."), [ZOO])
        self.assertEqual(links_in(f"“Me at the zoo” ({ZOO})"), [ZOO])
        self.assertEqual(links_in(f"{ZOO}\n{REEL}\r\n{ZOO}"), [ZOO, REEL])
        self.assertEqual(links_in(ZOO + REEL), [ZOO, REEL])

    def test_other_sites_and_things_that_are_no_links(self):
        self.assertEqual(links_in("https://vimeo.com/76979871?share=copy"), ["https://vimeo.com/76979871?share=copy"])
        self.assertEqual(links_in("vimeo.com/76979871"), ["https://vimeo.com/76979871"])
        for text in ("", "   ", "hello", "3.14 is about pi", "C:\\Users\\me\\film.mp4", "me@youtube.com"):
            self.assertEqual(links_in(text), [], text)

    def test_playlists(self):
        inside = links_in("https://www.youtube.com/watch?v=jNQXAC9IVRw&list=PL123&index=4")[0]
        self.assertEqual(playlist_of(inside), (ZOO, "https://www.youtube.com/playlist?list=PL123"))
        self.assertEqual(playlist_of(ZOO), (ZOO, None))
        for personal in ("RDjNQXAC9IVRw", "WL", "LL", "LM"):  # nobody else can open these
            self.assertEqual(links_in(f"{ZOO}&list={personal}"), [ZOO])

    def test_names_of_sites(self):
        self.assertEqual(site_of({"extractor_key": "YoutubeTab"}), "YouTube")
        self.assertEqual(site_of({"extractor_key": "Vimeo"}), "Vimeo")
        self.assertEqual(site_of({"extractor_key": "Generic", "webpage_url_domain": "example.com"}), "example.com")
        self.assertEqual([site_of_link(ZOO), site_of_link(REEL)], ["YouTube", "Instagram"])

    def test_covers_that_are_known_from_the_address(self):
        self.assertEqual(cover_of_link(ZOO), ["https://i.ytimg.com/vi/jNQXAC9IVRw/hqdefault.jpg"])
        self.assertEqual(cover_of_link(REEL), [])
