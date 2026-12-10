import {api,ApiError} from './api.js';
import type {CheckoutSession,Cart,Item,Order,Audit} from './domain.js';

export type CheckoutSnapshot={cart:Cart;orders:Order[];audit:Audit[]};
export function isMissingSession(error:unknown):boolean {
  return error instanceof ApiError && error.status===404 && error.message==='Checkout session not found';
}
export function isCartConflict(error:unknown):boolean {
  return error instanceof ApiError && error.status===409 && error.message==='Cart version changed';
}
// All three reads must succeed before publishing a fresh snapshot.
export async function loadCheckout(s:CheckoutSession):Promise<CheckoutSnapshot>{
  const [cart,orders,audit]=await Promise.all([api.cart(s),api.orders(s),api.audit(s)]);
  return {cart,orders:orders.orders,audit:audit.events};
}
export type UpdateOutcome=
  | {kind:'updated';cart:Cart}
  | {kind:'rejected';error:unknown;snapshot:CheckoutSnapshot}
  | {kind:'unsynchronized';error:unknown;syncError:unknown};
// Never replay a rejected or uncertain write. Only synchronize with reads.
export async function updateWithRecovery(s:CheckoutSession,version:number,items:Item[]):Promise<UpdateOutcome>{
  try{return {kind:'updated',cart:await api.update(s,version,items)}}
  catch(error){
    if(isMissingSession(error))return {kind:'unsynchronized',error,syncError:error};
    try{return {kind:'rejected',error,snapshot:await loadCheckout(s)}}
    catch(syncError){return {kind:'unsynchronized',error,syncError}}
  }
}
