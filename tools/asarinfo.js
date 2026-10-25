const fs=require('fs');
const p="E:/Ai agent/DeepSeek Harness/resources/app.asar";
const fd=fs.openSync(p,'r'); const b=Buffer.alloc(16); fs.readSync(fd,b,0,16,0); fs.closeSync(fd);
const jsonLen=b.readUInt32LE(12);
const buf=fs.readFileSync(p);
const json=JSON.parse(buf.slice(16,16+jsonLen).toString('utf8'));
const dataStart=8+b.readUInt32LE(4);
console.log('jsonLen',jsonLen,'dataStart',dataStart,'fileSize',buf.length,'trailing',buf.length-dataStart);
function walk(node,path){ if(node.files){ for(const k of Object.keys(node.files)) walk(node.files[k], path?path+'/'+k:k);} else { if(/dsh-web-frontend\/dist\/index\.html$/.test(path)) console.log(JSON.stringify({path,...node})); } }
walk(json,'');
console.log('unpacked entries:', Object.keys(json.files).length ? 'walking' : '');
let unp=0,tot=0; (function c(n){ if(n.files){for(const k in n.files)c(n.files[k]);} else {tot++; if(n.unpacked)unp++;} })(json);
console.log('files',tot,'unpacked',unp);
