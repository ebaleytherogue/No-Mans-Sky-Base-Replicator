// WebGL call-level regression test: no dependency on a physical GPU.
const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm'),path=require('node:path');
const source=fs.readFileSync(path.join(__dirname,'..','preview_gpu.js'),'utf8');
let serial=0,draws=[],uploads=[],deleted=0,bound=null;
const constants={ARRAY_BUFFER:1,ELEMENT_ARRAY_BUFFER:2,STATIC_DRAW:3,FLOAT:4,TRIANGLES:5,UNSIGNED_SHORT:6,NO_ERROR:0,COMPILE_STATUS:7,LINK_STATUS:8,RENDERER:9};
const gl=new Proxy({...constants,createBuffer:()=>++serial,createVertexArray:()=>++serial,createShader:()=>++serial,createProgram:()=>++serial,getShaderParameter:()=>true,getProgramParameter:()=>true,getExtension:()=>null,getParameter:()=> 'Test renderer',getError:()=>0,isContextLost:()=>false,bindBuffer:(target,buffer)=>{bound=buffer},bufferData:(target,values)=>uploads.push({target,buffer:bound,values:[...values]}),drawElementsInstanced:(...args)=>draws.push(args),deleteBuffer:()=>deleted++},{get:(o,k)=>o[k]??(()=>{})});
const canvas={width:0,height:0,getContext:kind=>kind==='webgl2'?gl:null};
const objects=Array.from({length:1000},(_,index)=>({index,ObjectID:'^FLOOR',Position:[index*.01,0,0],Up:[0,2,0],At:[0,0,1]}));
objects.push({index:1000,ObjectID:'^FLOOR',Position:[1000,0,0],Up:[0,2,0],At:[0,0,1]},{index:1001,ObjectID:'^MISSING',Position:[0,0,0],Up:[0,1,0],At:[0,0,1]},{index:1002,ObjectID:'^U_POWERLINE',Position:[0,0,0],Up:[0,1,0],At:[1,0,0]});
const DATA={objects,models:{FLOOR:{vertices:[[0,0,0],[1,0,0],[0,1,0]],indices:Array.from({length:300},(_,i)=>i%3)}}};
const camera={yaw:0,pitch:0,zoom:2,pan:[0,0],center:[0,0,0]};
const context=vm.createContext({canvas,DATA,camera,project:p=>[100+(p[0]-camera.center[0])*camera.zoom+camera.pan[0],100-(p[1]-camera.center[1])*camera.zoom+camera.pan[1],p[2]],partType:o=>o.ObjectID.slice(1),isWire:o=>o.ObjectID==='^U_POWERLINE',frame:()=>[[1,0,0],[0,1,0],[0,0,1]],sub:(a,b)=>a.map((v,i)=>v-b[i]),meshRadius:{FLOOR:1}});
vm.runInContext(source+'\nconst gpu=new PreviewGPU(canvas,DATA);',context);
const run=(key='same',selected=0)=>vm.runInContext(`gpu.render(DATA.objects,${JSON.stringify(key)},camera,1000,200,200,1,${selected})`,context);
const first=run();assert.equal(first.geometries,1);assert.equal(first.shaped.size,1001);assert.equal(first.instances,1000);assert.equal(first.triangles,100000);assert.equal(first.calls,1);assert.equal(draws[0][3],0);assert.equal(draws[0][4],1000);
assert.equal(uploads.filter(u=>u.target===gl.ELEMENT_ARRAY_BUFFER).length,1);const instances=uploads.find(u=>u.values.length===14000);assert.deepEqual(instances.values.slice(0,14),[2,0,0,0,2,0,0,0,2,0,0,0,0,0]);
const before=uploads.length;camera.pan=[2,5];camera.yaw=.5;run('same',5);assert.equal(uploads.length,before,'camera and selection must not re-upload geometry');run('filtered');assert.equal(uploads.filter(u=>u.target===gl.ELEMENT_ARRAY_BUFFER).length,1);assert.equal(deleted,2);assert.equal(canvas.width,200);
console.log('WebGL renderer: instancing, >65k triangles, culling, scale and cache passed.');
