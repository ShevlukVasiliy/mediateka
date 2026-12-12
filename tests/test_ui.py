"""Exercise the actual HTML and JS with deterministic bridge results."""

import pytest
from playwright.sync_api import sync_playwright

from app import page

FIXTURE = """
const long='ОченьДлинноеНазвание'.repeat(11);
const rows=Array.from({length:140},(_,i)=>({key:'a'+i, name:i===0?long:'Артист '+i, count:1234}));
const prefs={library:'/Music/'+long, dump:'/Downloads/'+long, selected:[], no_remixes:true, since:''};
window.pywebview={api:{
  preferences:async()=>prefs, save:async data=>Object.assign(prefs,data),
  scan:async()=>rows,account:async()=>({login:long,plus:true}),
  check:async key=>({name:key==='a0'?long:'Muse',artist_id:1, found:true,missing:[
    {id:1,title:long,type:'альбом',date:'2025',tracks:8,partial:true,
    missing_tracks:[{title:long,disc:1,number:3,available:true},{title:'Песня',disc:2,number:1,available:false}]},
    {id:2,title:'Альбом',type:'альбом',date:'2024',tracks:12,partial:false,missing_tracks:[]}
  ]}),
  download:async rows=>{window.downloaded=rows;return rows.length},
  jobs:async()=>Array.from({length:100},()=>({title:long,text:long,state:'error',log:[long]})),
  exclusions:async()=>long
}};
dispatchEvent(new Event('pywebviewready'));
"""
OVERFLOW = """() => [...document.querySelectorAll('body,main,aside,header,.line,.scroll,.album,.grow,dialog[open],.job,.actions,.bottom,.artistHead,.artist,#selection,.field,.empty,button')]
 .filter(e=>e.clientWidth && (e.scrollWidth>e.clientWidth+1 || e.getBoundingClientRect().right>innerWidth+1 || e.getBoundingClientRect().left< -1))
 .map(e=>[e.tagName,e.id,e.className,e.clientWidth,e.scrollWidth])"""


@pytest.mark.parametrize(
    "width,height,theme", [(680, 480, "light"), (1060, 720, "dark")]
)
def test_layout(width, height, theme, tmp_path):
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome", headless=True)
        tab = browser.new_page(
            viewport=dict(width=width, height=height), color_scheme=theme
        )
        errors = []
        tab.on("pageerror", lambda e: errors.append(str(e)))
        tab.set_content(page())
        tab.evaluate("()=>{" + FIXTURE + "}")
        tab.wait_for_selector(".artist")

        def verify():
            assert tab.evaluate(OVERFLOW) == []
            assert tab.evaluate("document.body.scrollHeight<=innerHeight+1")
            assert not errors

        verify()
        tab.click(".artist")
        tab.click("#run")
        tab.click(".album summary")
        tab.click("[data-group]")
        verify()
        tab.screenshot(path=str(tmp_path / f"{width}.png"))
        tab.click("#download")
        tab.wait_for_function("window.downloaded?.length===2")
        for selectors in (
            ["#prefs"],
            ["#filters"],
            ["#queue"],
            ["#links"],
            ["#more", "#exclude"],
            ["#more", "#maintain"],
        ):
            for sel in selectors:
                tab.click(sel)
            verify()
            tab.click("#close")
        browser.close()
