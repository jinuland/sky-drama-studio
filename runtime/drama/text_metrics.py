"""Transparent text-only speech metrics; keep raw and numeric-normalized CER."""
import re, unicodedata

def sino_number(value):
    number=int(value)
    if number==0:return '영'
    if not 0<number<10000:return value
    result=''
    for divisor,unit in [(1000,'천'),(100,'백'),(10,'십'),(1,'')]:
        digit,number=divmod(number,divisor)
        if digit:result+=('' if digit==1 and divisor>1 else '일이삼사오육칠팔구'[digit-1])+unit
    return result

def normalize(text, numbers=False):
    text=re.sub(r'[^가-힣a-z0-9]','',unicodedata.normalize('NFC',text).lower())
    # These duration/currency units use Sino-Korean numerals. Avoid ambiguous
    # native-count units such as hours/age; do not equate different numbers.
    if numbers:text=re.sub(r'\d+(?=년|개월|원)',lambda m:sino_number(m[0]),text)
    return text

def cer(reference,hypothesis,numbers=False):
    r,h=normalize(reference,numbers),normalize(hypothesis,numbers);previous=list(range(len(h)+1))
    for i,x in enumerate(r,1):
        current=[i]
        for j,y in enumerate(h,1):current.append(min(previous[j]+1,current[-1]+1,previous[j-1]+(x!=y)))
        previous=current
    return round(previous[-1]/max(1,len(r)),4)
