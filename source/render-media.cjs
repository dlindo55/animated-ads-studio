// Deterministic local capture: seek every CSS animation to each output frame.
const fs = require('fs');
const {spawn} = require('child_process');
const {once} = require('events');
const {chromium} = require(process.env.STUDIO_PLAYWRIGHT);
(async () => {
  const folder = process.argv[2];
  const config = JSON.parse(fs.readFileSync(folder + '/config.json'));
  const browser = await chromium.launch({executablePath: process.env.STUDIO_CHROME});
  try {
    const page = await browser.newPage({viewport:{width:config.width,height:config.height},deviceScaleFactor:1});
    await page.route('**/*', route => route.abort());
    await page.setContent(config.html, {waitUntil:'load'});
    await page.evaluate(async () => {
      await document.fonts.ready;
      await Promise.all([...document.images].map(img => img.decode().catch(()=>{})));
      const ad = document.querySelector('.ad');
      ad.classList.add('manual-replay','playing');
      ad.classList.remove('playback-paused');
    });
    const fps = config.format === 'mp4' ? 30 : 12;
    const frames = Math.ceil(config.duration * fps);
    const args = ['-y','-loglevel','error','-f','image2pipe','-vcodec','mjpeg','-framerate',String(fps),'-i','pipe:0'];
    if (config.format === 'mp4') {
      args.push('-i',folder+'/audio.mp3','-map','0:v:0','-map','1:a:0',
        '-c:v','libx264','-preset','fast','-crf','20','-pix_fmt','yuv420p','-c:a','aac','-b:a','192k',
        '-t',String(config.duration),'-movflags','+faststart',folder+'/output.mp4');
    } else {
      args.push('-filter_complex','[0:v]split[a][b];[a]palettegen=max_colors=256[p];[b][p]paletteuse=dither=sierra2_4a','-loop','0',folder+'/output.gif');
    }
    const encoder = spawn(process.env.STUDIO_FFMPEG || 'ffmpeg', args);
    let errors = '';
    encoder.stderr.on('data', data => errors += data);
    encoder.stdin.on('error', ()=>{});
    const completed = new Promise((resolve,reject)=>{
      encoder.on('error',reject);
      encoder.on('close',code=>code===0?resolve():reject(new Error(errors || 'Video encoder failed.')));
    });
    completed.catch(()=>{});
    for (let frame=0;frame<frames;frame++) {
      await page.evaluate(time => {
        document.querySelector('.ad').classList.remove('playback-paused');
        for (const animation of document.getAnimations()) {animation.pause();animation.currentTime=time;}
      },frame*1000/fps);
      const bytes = await page.screenshot({type:'jpeg',quality:95,animations:'allow'});
      if (!encoder.stdin.write(bytes)) await once(encoder.stdin,'drain');
      if (frame % fps === 0) console.log(JSON.stringify({progress:Math.round(100*frame/frames)}));
    }
    encoder.stdin.end();
    await completed;
  } finally {await browser.close();}
})().catch(error=>{console.error(error.message);process.exit(1)});
