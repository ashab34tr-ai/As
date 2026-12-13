const {chromium}=require('playwright');const fs=require('fs');
(async()=>{const FPS=30,DUR=14.45;fs.mkdirSync('frames',{recursive:true});
const b=await chromium.launch();const p=await b.newPage({viewport:{width:1080,height:1920}});
await p.goto('file://'+process.cwd()+'/hud_scatter.html');await p.waitForTimeout(400);
const n=Math.round(FPS*DUR);
for(let i=0;i<n;i++){await p.evaluate(t=>window.setT(t),i/FPS);await p.screenshot({path:`frames/${String(i).padStart(4,'0')}.png`,omitBackground:true})}
await b.close();console.log('frames',n)})();
