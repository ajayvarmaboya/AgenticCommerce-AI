import type {Product,Cart,Item,CheckoutSession,Proposal,Order,Audit,Message,AgentReply} from './domain.js';
export class ApiError extends Error {
  constructor(public status:number,public code:string,message:string,public requestId:string|null,public retryAfter:string|null){super(message);this.name='ApiError';}
}
export async function request<T>(path:string,method='GET',body?:unknown,key?:string):Promise<T>{
  let response:Response;
  try{response=await fetch('/api'+path,{method,headers:{...(body!==undefined?{'Content-Type':'application/json'}:{}),...(key?{'X-Checkout-Key':key}:{})},...(body!==undefined?{body:JSON.stringify(body)}:{}),cache:'no-store'});}catch{throw new ApiError(0,'network_error','Could not reach the backend. Check the server and connection.',null,null);}
  const data=await response.json().catch(()=>null);
  if(!response.ok) throw new ApiError(response.status,typeof data?.code==='string'?data.code:'http_'+response.status,typeof data?.detail==='string'?data.detail:'Request failed. Check your input or try again.',response.headers.get('X-Request-ID'),response.headers.get('Retry-After'));
  if(data===null)throw new ApiError(response.status,'invalid_response','Backend returned an invalid response.',response.headers.get('X-Request-ID'),null);
  return data as T;
}
const base=(s:CheckoutSession)=>'/checkout/'+encodeURIComponent(s.session_id);
export const api={
  ready:()=>request<{status:string;database:string;llm_checked:boolean}>('/health/ready'),
  catalog:()=>request<{products:Product[];currency:string}>('/catalog'),
  conversation:()=>request<{session_id:string}>('/sessions','POST'),
  history:(sid:string)=>request<{messages:Message[]}>('/sessions/'+encodeURIComponent(sid)+'/history'),
  clear:(sid:string)=>request<{cleared:boolean}>('/sessions/'+encodeURIComponent(sid),'DELETE'),
  chat:(sid:string,message:string)=>request<AgentReply>('/memory-agent','POST',{session_id:sid,message}),
  checkout:()=>request<CheckoutSession>('/checkout/sessions','POST'),
  cart:(s:CheckoutSession)=>request<Cart>(base(s)+'/cart','GET',undefined,s.checkout_key),
  update:(s:CheckoutSession,version:number,items:Item[])=>request<Cart>(base(s)+'/cart','PUT',{expected_version:version,items:items.map(i=>({product_id:i.product_id,quantity:i.quantity}))},s.checkout_key),
  propose:(s:CheckoutSession)=>request<Proposal>(base(s)+'/proposals','POST',undefined,s.checkout_key),
  decide:(s:CheckoutSession,pid:string,approved:boolean)=>request<Order|{status:'cancelled';proposal_id:string;order_created:false}>(base(s)+'/proposals/'+encodeURIComponent(pid)+'/decision','POST',{approved},s.checkout_key),
  orders:(s:CheckoutSession)=>request<{orders:Order[]}>(base(s)+'/orders','GET',undefined,s.checkout_key),
  audit:(s:CheckoutSession)=>request<{events:Audit[]}>(base(s)+'/audit','GET',undefined,s.checkout_key)
};
