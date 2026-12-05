// Builds out/index.html: one file with Helio's frame (sidebar, loading screen). The farm and the dashboard are the
// Command Centre's live pages, so Helio is served next to them by the gateway (copied to public/helio.html).
import {build} from 'esbuild';
import {readFileSync,writeFileSync,mkdirSync} from 'node:fs';

const result=await build({
  entryPoints:['src/helio.js'],bundle:true,format:'esm',minify:true,write:false,target:'es2022',
  loader:{'.css':'text'},legalComments:'eof'
});
const app=result.outputFiles[0].text.replace(/<\/script/gi,'<\\/script');
const html=readFileSync('template.html','utf8').replace('/*APP*/',()=>app);
mkdirSync('out',{recursive:true});
writeFileSync('out/index.html',html);
console.log('out/index.html',(html.length/1024).toFixed(0)+' KB');
