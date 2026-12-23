"""Real Chromium localhost test, with stubbed speech APIs (no microphone needed)."""
from pathlib import Path
from playwright.sync_api import sync_playwright, expect

BASE="http://127.0.0.1:8000"
OUT=Path("browser-evidence");OUT.mkdir(exist_ok=True)
def demo(page,allergen=""):
    page.locator("#demoTab").click()
    page.locator("#allergens").fill(allergen)
    page.locator("#authSubmit").click()
    expect(page.locator("#authDialog")).not_to_be_visible(timeout=15000)
def prompt(page,message):
    page.locator("#message").fill(message)
    page.locator("#send").click()

with sync_playwright() as p:
    browser=p.chromium.launch()
    context=browser.new_context(viewport={"width":1440,"height":960},permissions=["clipboard-read","clipboard-write"])
    page=context.new_page()
    # A controlled stand-in for the browser speech APIs tests UI wiring only.
    page.add_init_script("""window.__spoken=[];
        Object.defineProperty(window,'SpeechRecognition',{value:class {
          start(){this.onresult({results:[[{transcript:'Find spicy food under 300'}]]});}
        }});
        Object.defineProperty(window,'speechSynthesis',{value:{
          speak(u){window.__spoken.push(u.text);},cancel(){}
        }});""")
    page.goto(BASE);demo(page,"peanut")
    page.screenshot(path=OUT/"01-home.png",full_page=True)
    page.locator("#mic").click()
    expect(page.locator("#message")).to_have_value("Find spicy food under 300")
    expect(page.locator(".message.user")).to_have_count(0)
    page.locator("#speakToggle").click()
    prompt(page,"Order something spicy under ₹300 that arrives in 30 minutes, no peanuts, I am vegetarian")
    expect(page.locator("#confirm")).to_be_enabled(timeout=30000)
    expect(page.locator("#confirm")).to_be_visible()
    total=page.locator("#total").inner_text()
    assert 0<float(total.replace("₹","").replace(",",""))<=300,total
    assert page.evaluate("window.__spoken.length")>=1
    expect(page.locator("#tracking")).not_to_be_visible()
    page.screenshot(path=OUT/"02-preview.png",full_page=True)
    page.set_viewport_size({"width":390,"height":844})
    expect(page.locator("#mobileCart")).to_be_visible()
    expect(page.locator("#mobileCart")).to_contain_text(total)
    page.locator("#mobileCart").click()
    expect(page.locator("#confirm")).to_be_visible()
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
    page.screenshot(path=OUT/"03-mobile-cart.png",full_page=True)
    page.locator("#backToChat").click()
    page.set_viewport_size({"width":1440,"height":960})
    page.locator("#confirm").click()
    expect(page.locator("#tracking")).to_contain_text("Order TG-",timeout=30000)
    # Real SSE delivery runs through every lifecycle state at a faster CI-only rate.
    for state in ["accepted","preparing","out for delivery","delivered"]:
        expect(page.locator("#messages")).to_contain_text("Order update: "+state,timeout=20000)
    page.screenshot(path=OUT/"04-delivered.png",full_page=True)
    # Two genuinely isolated browser profiles share a draft by invite link.
    page.locator("#groupBtn").click();page.locator("#groupCreate").click()
    expect(page.locator("#copyInvite")).to_be_visible(timeout=15000)
    page.locator("#copyInvite").click()
    invite=page.evaluate("navigator.clipboard.readText()")
    assert "#group=" in invite
    guest=browser.new_context(viewport={"width":1100,"height":850}).new_page()
    guest.goto(invite);demo(guest)
    expect(guest.locator("#groupDialog")).to_be_visible()
    guest.locator("#groupJoin").click()
    expect(guest.locator("#groupInfo")).to_contain_text("2 members",timeout=15000)
    expect(guest.locator("#groupMenu button").first).to_be_visible()
    guest.locator("#groupMenu button").first.click()
    expect(guest.locator("#groupList")).to_contain_text("You")
    expect(page.locator("#groupList")).not_to_contain_text("No dishes yet.",timeout=15000)
    expect(guest.locator("#groupImport")).not_to_be_visible()
    page.screenshot(path=OUT/"05-shared-draft.png",full_page=True)
    page.locator("#groupImport").click()
    expect(page.locator("#confirm")).to_be_enabled(timeout=30000)
    expect(page.locator("#cartCount")).to_have_text("1")
    page.screenshot(path=OUT/"06-group-preview.png",full_page=True)
    print("PASS: cart preview, mobile layout, stubbed voice input/output, all SSE stages, two isolated browser profiles, shared invite and group import.")
    browser.close()
