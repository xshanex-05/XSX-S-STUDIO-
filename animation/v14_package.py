from PIL import Image, ImageDraw, ImageFont
import os
F='output/final'
def font(s):
    for p in ['/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf']:
        if os.path.exists(p): return ImageFont.truetype(p,s)
    return ImageFont.load_default()
def sheet(out,title,items,cols=4,w=390):
    rows=(len(items)+cols-1)//cols; h=int(w*16/9); H=90+rows*(h+42)
    im=Image.new('RGB',(cols*w,H),(8,12,22)); d=ImageDraw.Draw(im)
    d.text((18,18),title,font=font(30),fill=(255,240,210))
    for i,(label,path) in enumerate(items):
        x=(i%cols)*w; y=90+(i//cols)*(h+42)
        p=Image.open(path).convert('RGB'); p.thumbnail((w,h))
        im.paste(p,(x+(w-p.width)//2,y)); d.text((x+10,y+h+8),label,font=font(20),fill=(255,240,210))
    im.save(os.path.join(F,out))
sheet('xsx-v14-before-after.png','XSX VISUAL UPGRADE v5 / v8 / v13 / v14 PHONE 390',[
 ('v5',f'{F}/xsx-props-sound-demo-v5.png'),('v8',f'{F}/xsx-props-sound-demo-v8.png'),
 ('v13',f'{F}/xsx-props-sound-demo-v13.png'),('v14',f'{F}/xsx-props-sound-demo-v14.png')])
sheet('xsx-v14-character-sheet.png','XSX v14 CHARACTER SHEET',[
 ('FULL',f'{F}/xsx-props-sound-demo-v14.png'),('FACE',f'{F}/face-v14-sheet.png'),
 ('HANDS',f'{F}/hands-v14-sheet.png'),('DEFORMATION',f'{F}/hands-v14-deformation.png')],cols=2,w=780)
print('done')
