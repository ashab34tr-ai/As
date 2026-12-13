const {chromium}=require('playwright');
(async()=>{const b=await chromium.launch();const p=await b.newPage({viewport:{width:1080,height:1920}});
await p.goto('file://'+process.cwd()+'/hud.html');await p.waitForTimeout(300);
await p.screenshot({path:'hud_frame.png',omitBackground:true});await b.close()})();
