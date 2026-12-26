import asyncio
from types import SimpleNamespace

import image_sources
import skills


def test_links_and_replied_messages():
    assert image_sources.linked_image("gif this https://a.com/cat.PNG?x=1", any_link=False).filename == "cat.PNG"
    assert image_sources.linked_image("see https://a.com/page", any_link=False) is None
    msg = SimpleNamespace(content="<https://a.com/x.jpg>", attachments=[], embeds=[])
    assert image_sources.message_image(msg, any_link=True).filename == "x.jpg"


def test_plugged_into_skills_and_refuses_private_addresses():
    assert skills.Ctx.find_image is image_sources.find_image

    async def run():
        try:
            await image_sources.RemoteImage("http://127.0.0.1/a.png").read()
        except ValueError:
            return True
        return False

    assert asyncio.run(run())


def test_gif_this_on_a_reply_forces_the_converter():
    main = SimpleNamespace(forced_skill=lambda text, sctx: None)
    image_sources._patch_forcing(main)
    assert main.forced_skill("yuki gif this", SimpleNamespace(reply_to_id=5)) == "convert_image"
    assert main.forced_skill("yuki hi", SimpleNamespace(reply_to_id=5)) is None
