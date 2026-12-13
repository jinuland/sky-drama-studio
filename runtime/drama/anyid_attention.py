"""Single-sample SDPA adapter preserving AnyID's actual key lengths."""
import torch
from torch.nn import functional as F

def reference_attention(q,k,v,q_lens=None,k_lens=None,dropout_p=0.0,softmax_scale=None,q_scale=None,
                        causal=False,window_size=(-1,-1),deterministic=False,dtype=torch.bfloat16,version=None):
    # These are the released single-GPU inference settings. Reject unsupported
    # layouts rather than silently dropping padding or a sliding-window mask.
    if q.shape[0]!=1 or causal or tuple(window_size)!=(-1,-1):
        raise ValueError('AnyID SDPA adapter supports one sample with full noncausal attention.')
    if q_lens is not None and int(q_lens[0])!=q.shape[1]:
        raise ValueError('Unexpected padded query sequence in AnyID inference.')
    count=int(k_lens[0]) if k_lens is not None else k.shape[1]
    if not 0<count<=k.shape[1]:raise ValueError('Invalid AnyID key length.')
    output_dtype=q.dtype
    compute_dtype=v.dtype if v.dtype in (torch.float16,torch.bfloat16) else dtype
    query=q.transpose(1,2).to(compute_dtype)
    if q_scale is not None:query=query*q_scale
    key=k[:,:count].transpose(1,2).to(compute_dtype)
    value=v[:,:count].transpose(1,2).to(compute_dtype)
    result=F.scaled_dot_product_attention(query,key,value,dropout_p=dropout_p,scale=softmax_scale,
                                         enable_gqa=query.shape[1]!=key.shape[1])
    return result.transpose(1,2).contiguous().to(output_dtype)
