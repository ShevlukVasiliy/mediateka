"""Capture README previews from the app with an offline, fictional catalogue."""

from playwright.sync_api import sync_playwright

from app import page

CATALOGUE = """
const names=['Август','Ближний свет','Вторая смена','Два берега','Лунный сад','Маяк','Медленный поезд','Окна','Параллели','Северный ветер','Синие горы','Тихий город','Фонари','Южная линия'];
const releases=[
  [['Утренний рейс','2026-09-12',12,['За мостом','Пятый вагон']],['Письмо домой','2026-04-07',1],['Между городами','2025-11-14',9]],
  [['Береговая линия','2026-07-10',8,['Волны']],['Короткие ночи','2025-06-21',1],['На рассвете','2024-03-28',10]]
];
window.pywebview={api:{
  preferences:async()=>({selected:['0','1'],no_remixes:true,to_music:true}),
  scan:async()=>names.map((name,i)=>({key:String(i),name,count:[29,16,24,58,12,3,33,14,9,20,82,45,21,17][i]})),
  account:async()=>({plus:true}),save:async()=>{},
  check:async key=>({name:names[key],found:true,artist_id:+key+1,
    missing:releases[key].map(([title,date,tracks,absent=[]],i)=>({
      title,date,tracks,id:+key*10+i+1,type:tracks===1?'сингл':'альбом',partial:!!absent.length,
      missing_tracks:absent.map((title,j)=>({title,number:4+j*5,disc:1,available:true}))
    }))
  })
}};
dispatchEvent(new Event('pywebviewready'));
"""

if __name__ == "__main__":
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome")
        tab = browser.new_page(
            viewport={"width": 960, "height": 690}, device_scale_factor=2
        )
        tab.set_content(page())
        tab.evaluate("()=>{" + CATALOGUE + "}")
        tab.click("#run")
        tab.click("summary")
        tab.click("[data-pick='1']")
        tab.click("[data-pick='11']")
        for theme in ("light", "dark"):
            tab.emulate_media(color_scheme=theme)
            tab.screenshot(path=f"docs/{theme}.png")
        browser.close()
