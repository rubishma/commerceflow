import {test} from 'node:test'
import {strict as assert} from 'node:assert'
import {qs,fmt,ms} from './src/model.ts'
test('查询参数保留零和布尔值并正确编码中文与分隔符',()=>{
 const args=new URLSearchParams(qs({q:'木禾&日用',skus:'A,B',first:0,desc:false,cat:'',v:null}))
 assert.deepEqual(Object.fromEntries(args),{q:'木禾&日用',skus:'A,B',first:'0',desc:'false'})
})
test('空值不显示成零或虚假百分比',()=>{
 assert.equal(fmt(null,'%'),'暂无数据')
 assert.equal(fmt(0,'%'),'0%')
 assert.equal(fmt(-2.54,'%'),'-2.54%')
})
test('计时边界保留正确单位',()=>{
 assert.equal(ms(null),'—')
 assert.equal(ms(0),'0 ms')
 assert.equal(ms(999),'999 ms')
 assert.equal(ms(1500),'1.50 秒')
})

