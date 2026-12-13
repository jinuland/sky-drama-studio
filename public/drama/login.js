const form=document.getElementById('login-form'),submit=document.getElementById('login-submit'),error=document.getElementById('login-error');
form.onsubmit=async event=>{
 event.preventDefault();submit.disabled=true;error.textContent='';
 try{
  const response=await fetch('/api/auth/login',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({username:form.username.value,password:form.password.value})});
  const body=await response.json();if(!response.ok)throw new Error(body.detail||'로그인하지 못했습니다.');
  const next=new URLSearchParams(location.search).get('next')||'/';
  const target=new URL(next,location.origin);
  location.replace(target.origin===location.origin?target.pathname+target.search:'/');
 }catch(e){error.textContent=e.message;submit.disabled=false;}
};
