export interface Product {id:number;name:string;category:string;price:number;stock:number}
export interface Item {product_id:number;quantity:number}
export interface Line extends Item {name:string;unit_price:number;line_total:number}
export interface Quote {items:Line[];total:number;currency:string}
export interface Cart extends Quote {cart_version:number}
export interface CheckoutSession {session_id:string;checkout_key:string;cart_version:number}
export interface Proposal extends Quote {proposal_id:string;cart_version:number;status:string;expires_at:number;requires_confirmation:boolean}
export interface Order extends Quote {order_id:string;proposal_id:string;created_at:number;status:string;simulated:boolean}
export interface Audit {event:string;reference:string|null;created_at:number}
export interface Message {role:'user'|'assistant';content:string}
export interface ToolTrace {round:number;tool:string;arguments:unknown;result:Record<string,unknown>}
export interface AgentReply {answer:string;tool_trace:ToolTrace[];node_trace:string[];rounds:number;tool_call_count:number;order_created:false;memory_used?:boolean}
export const money=(n:number)=>new Intl.NumberFormat('en-IN',{style:'currency',currency:'INR',maximumFractionDigits:0}).format(n);
export function changeQuantity(items:Item[], id:number, delta:number):Item[] {
  if(!Number.isInteger(id)||id<=0||!Number.isInteger(delta)) throw new Error('Invalid cart change');
  const old=items.find(x=>x.product_id===id)?.quantity??0;
  const qty=old+delta;
  if(qty>10) throw new Error('Maximum 10 units per product');
  return [...items.filter(x=>x.product_id!==id).map(x=>({product_id:x.product_id,quantity:x.quantity})),...(qty>0?[{product_id:id,quantity:qty}]:[])].sort((a,b)=>a.product_id-b.product_id);
}
export function canApprove(p:Proposal|null,cart:Cart|null,now:number,busy:boolean):boolean {
  return !busy&&!!p&&!!cart&&p.status==='pending'&&p.requires_confirmation===true&&p.cart_version===cart.cart_version&&p.expires_at>now&&p.items.length>0;
}
export function filterProducts(products:Product[],query:string,category:string,budget:number|null,available:boolean):Product[]{
  return products.filter(p=>(category==='all'||p.category===category)&&p.name.toLowerCase().includes(query.trim().toLowerCase())&&(budget===null||p.price<=budget)&&(!available||p.stock>0));
}
export function parseCheckout(raw:string|null):CheckoutSession|null {
  try {const x=JSON.parse(raw??'null');return x&&typeof x.session_id==='string'&&/^[a-f0-9]{32}$/.test(x.session_id)&&typeof x.checkout_key==='string'&&x.checkout_key.length>0&&x.checkout_key.length<=128&&Number.isInteger(x.cart_version)&&x.cart_version>=0?x:null;}catch{return null;}
}
