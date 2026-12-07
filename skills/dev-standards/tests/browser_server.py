#!/usr/bin/env python3
"""Local-only browser acceptance harness. No business demo or external network."""
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
import json

ROOT = Path(__file__).resolve().parents[1]
PAGE = r'''<!doctype html><html lang="zh-Hans"><meta charset="utf-8"><title>通信 SDK 浏览器验收</title>
<style>body{font:16px system-ui;margin:30px} iframe{width:480px;height:70px}pre{white-space:pre-wrap}button{padding:10px}</style>
<h1>通信 SDK 浏览器验收</h1><button id="run">运行完整验收</button><pre id="results">等待执行</pre><div id="frames"></div>
<script src="/bridge.js"></script><script>
const results=document.querySelector('#results');
const wait=ms=>new Promise(r=>setTimeout(r,ms));
async function until(fn){for(let i=0;i<100;i++){if(fn())return;await wait(30);}throw Error('condition timeout');}
document.querySelector('#run').onclick=async()=>{
 let passed=0,failed=0;results.textContent='';
 const test=async(name,fn)=>{try{await fn();passed++;results.textContent+='PASS '+name+'\n';}catch(e){failed++;results.textContent+='FAIL '+name+': '+e.message+'\n';}};
 const assert=(v,msg='assertion failed')=>{if(!v)throw Error(msg);};
 const frame=document.createElement('iframe');document.querySelector('#frames').replaceChildren(frame);
 const errors=[],events=[];
 const bridge=DevBridge.mount(frame,{sdk:'/bridge.js',css:['/shared.css'],allowedResources:['/bridge.js','/shared.css'],state:{locale:'en',revision:0},timeout:600,onError:e=>errors.push(e.message),onEvent:e=>events.push(e)});
 bridge.update({locale:'ar',revision:1});frame.src='/child';
 await test('首次注入、ready前更新、完整状态、RTL',async()=>{await until(()=>frame.contentDocument.documentElement.lang==='ar');assert(frame.contentDocument.documentElement.dir==='rtl');assert(frame.contentWindow.states.length===1);});
 await test('重复接入不重复注入资源或监听副作用',async()=>{await bridge.reconnect();await wait(100);assert(frame.contentDocument.querySelectorAll('[data-devbridge-resource]').length===2);bridge.update({locale:'zh-Hant',revision:2});await until(()=>frame.contentDocument.documentElement.lang==='zh-Hant');assert(frame.contentWindow.states.filter(s=>s.revision===2).length===1);});
 await test('子页事件白名单',async()=>{frame.contentWindow.DevBridgeChild.emit('refresh');await until(()=>events.length===1);let rejected=false;try{frame.contentWindow.DevBridgeChild.emit('execute');}catch(e){rejected=true;}assert(rejected);});
 await test('重复修订、非法状态拒绝',async()=>{let count=0;for(const s of [{locale:'en',revision:2},{locale:'unknown',revision:3},{locale:'en',revision:3,script:'bad'}]){try{bridge.update(s);}catch(e){count++;}}assert(count===3);});
 await test('伪造来源消息不改变状态',async()=>{window.postMessage({protocol:'dev-standards/1',type:'state',session:'fake',payload:{locale:'ar',revision:100}},location.origin);await wait(80);assert(frame.contentDocument.documentElement.lang==='zh-Hant');});
 await test('子页刷新恢复最新状态',async()=>{frame.contentWindow.location.reload();await until(()=>frame.contentWindow.states&&frame.contentWindow.states.length===1&&frame.contentDocument.documentElement.lang==='zh-Hant');});
 await test('资源白名单拒绝',async()=>{let rejected=false;try{DevBridge.mount(frame,{sdk:'/bad.js',allowedResources:['/bridge.js'],state:{locale:'en',revision:0}});}catch(e){rejected=true;}assert(rejected);});
 await test('语言来源优先级与q权重',async()=>{const f=DevBridge.selectLocale;assert(f({query:'ar',cookie:'en',acceptLanguage:'zh-Hans',defaultLocale:'en'})==='ar');assert(f({query:'bad',cookie:'zh-Hant',acceptLanguage:'en',defaultLocale:'en'})==='zh-Hant');assert(f({acceptLanguage:'en;q=0.1, ar;q=0.9',defaultLocale:'en'})==='ar');assert(f({acceptLanguage:'ar;q=0,xx;q=1',defaultLocale:'zh-Hans'})==='zh-Hans');let rejected=false;try{f({});}catch(e){rejected=true;}assert(rejected);});
 await test('毫秒显示与无效值拒绝',async()=>{const d=new Date(2026,11,7,8,9,10);assert(DevBridge.formatTime(d.getTime())==='2026-12-07 08:09:10');for(const v of [null,'100',NaN,1.2,Number.MAX_SAFE_INTEGER]){let rejected=false;try{DevBridge.formatTime(v);}catch(e){rejected=true;}assert(rejected);}});
 await test('纽约夏令时边界与客户端当前时区',async()=>{const local=new Intl.DateTimeFormat('en',{timeZoneName:'longOffset'}).resolvedOptions().timeZone;assert(typeof local==='string');const before=Date.UTC(2026,2,8,6,59,59),after=before+1000;const fmt=new Intl.DateTimeFormat('en-US',{timeZone:'America/New_York',hour:'2-digit',minute:'2-digit',second:'2-digit',hour12:false});assert(fmt.format(before)==='01:59:59');assert(fmt.format(after)==='03:00:00');assert(DevBridge.formatTime(after).length===19);});
 await test('资源失败可见上报',async()=>{const bad=document.createElement('iframe');document.querySelector('#frames').append(bad);const faults=[];const b=DevBridge.mount(bad,{sdk:'/missing.js',allowedResources:['/missing.js'],state:{locale:'en',revision:0},timeout:200,onError:e=>faults.push(e.message)});bad.src='/child';await until(()=>faults.length>0);assert(faults[0].includes('Resource'));b.dispose();bad.remove();});
 await test('CSP阻止注入时报告失败而不关闭策略',async()=>{const bad=document.createElement('iframe');document.querySelector('#frames').append(bad);const faults=[];const b=DevBridge.mount(bad,{sdk:'/bridge.js',allowedResources:['/bridge.js'],state:{locale:'en',revision:0},timeout:200,onError:e=>faults.push(e.message)});bad.src='/blocked';await until(()=>faults.length>0);assert(faults[0].includes('Resource'));b.dispose();bad.remove();});
 bridge.dispose();assert(errors.length===0,errors.join(','));results.textContent+='TOTAL '+passed+' PASS / '+failed+' FAIL';
};</script></html>'''
CHILD = b'''<!doctype html><html><meta charset="utf-8"><title>child</title><p>Acceptance child</p><script>window.states=[];addEventListener('devbridge:state',e=>states.push(e.detail));</script></html>'''

class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        path = self.path.split('?')[0]
        data, mime = None, 'text/html; charset=utf-8'
        if path == '/':
            data = PAGE.encode('utf-8')
        elif path in ('/child', '/blocked'):
            data = CHILD
        elif path == '/bridge.js':
            data, mime = (ROOT / 'assets/communication/bridge.js').read_bytes(), 'text/javascript'
        elif path == '/shared.css':
            data, mime = b'html{font-family:system-ui}', 'text/css'
        if data is None:
            self.send_error(404)
            return
        self.send_response(200)
        self.send_header('Content-Type', mime)
        if path == '/blocked':
            self.send_header('Content-Security-Policy', "script-src 'none'")
        self.end_headers()
        self.wfile.write(data)

if __name__ == '__main__':
    HTTPServer(('127.0.0.1', 8766), Handler).serve_forever()
