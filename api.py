import os
from flask import Flask, request, jsonify
import base64
import io
from PIL import Image
import openai
import uuid
from io import BytesIO
import numpy as np


app = Flask(__name__)

os.environ['OPENAI_API_KEY'] = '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'

client = openai.OpenAI()

def encode_image(image_path):
    with open(image_path, "rb") as img_file:
        return base64.b64encode(img_file.read()).decode("utf-8")

def invert_mask(mask_image: Image.Image) -> Image.Image:
    mask = mask_image.convert("L")
    mask_array = np.array(mask)
    inverted_array = 255 - mask_array
    inverted_mask = Image.fromarray(inverted_array)
    return inverted_mask

def convert_to_png(source_path, target_path):
    img = Image.open(source_path)
    img.save(target_path, format="PNG")
    return target_path

@app.route('/health', methods=['GET'])
def health_check():
    print("Hello")
    return {'status': 'ok'}, 200

def pil_to_base64(image):
    """Convert PIL image to base64 string"""
    buffer = io.BytesIO()
    image.save(buffer, format='PNG')
    return base64.b64encode(buffer.getvalue()).decode('utf-8')

def base64_to_pil(base64_string):
    """Convert base64 string to PIL image"""
    image_data = base64.b64decode(base64_string)
    return Image.open(io.BytesIO(image_data))


def resize_to_supported(image: Image.Image) -> Image.Image:
    """Resize image to one of OpenAI's supported aspect ratios."""
    SUPPORTED_SIZES = [(1024, 1024), (1024, 1536), (1536, 1024)]
    w, h = image.size
    ar = w / h
    best = min(SUPPORTED_SIZES, key=lambda s: abs((s[0] / s[1]) - ar))
    return image.resize(best, Image.LANCZOS)

def pick_size_for_aspect(w, h):
    choices = [(1024, 1024), (1024, 1536), (1536, 1024)]
    ar = w / h
    best = min(choices, key=lambda wh: abs((wh[0]/wh[1]) - ar))
    return f"{best[0]}x{best[1]}"

def to_png_rgba_bytes(img: Image.Image) -> bytes:
    """Convert any PIL image (JPEG, etc.) to PNG RGBA bytes for images.edit()."""
    if img.mode != "RGBA":
        img = img.convert("RGBA")
    buf = BytesIO()
    img.save(buf, format="PNG")
    buf.name = "input.png"
    buf.seek(0)
    return buf



@app.route('/image/generate', methods=['POST'])
def generate_image():
    try:
        data = request.json
        prompt = data.get("prompt")
        image_path = data.get("image_name")
        image_caption = data.get("image_caption")
        full_image_path = os.path.join('Images', image_path)
        mask_image_b64 = data.get('mask_image', None)
        print("Here")
        print(Image.open(full_image_path).size)
        
        if not mask_image_b64:
            image_generation_prompt = f"""Generate an image using the following cues:
            ## IMAGE CONTEXT
            {image_caption}

            ## BRAND GUIDELINES
            - Colors: purple (#5b0088), orange (#ff601b), pink (#fe326e), and yellow (#ffcc00) 
            - Fonts: Saira 
            - Style: Contemporary vector illustration, Vibrant gradient backgrounds, Professional gaming aesthetic, Clean modern typography, Mobile gaming art
            - If CTA buttons are present: Make it a rectangular button. Use a gradient from #59dd09 to #1a9d0c, keep the underside of the rectangle #01630a


            ## USER REQUEST (PRIORITIZE THIS)
            {prompt}

            If conflicts arise, follow the USER REQUEST.
            """
            ref_img = Image.open(full_image_path).convert("RGBA")
            ref_png = BytesIO()
            # ref_img.convert("RGB").save(ref_png, format="PNG")
            ref_img.save(ref_png, format="PNG")
            ref_png.name = "input.png"
            ref_png.seek(0)
            size = pick_size_for_aspect(*ref_img.size)

            resp = client.images.edit(
                model="gpt-image-1",
                image=ref_png,
                prompt=image_generation_prompt,
                size=size,
                quality = "high",
                input_fidelity = "high"
            )

            out_b64 = resp.data[0].b64_json
            with open("style_similar_ouput.png", "wb") as f:
                f.write(base64.b64decode(out_b64))

            image_base64 = out_b64
            unique_id = uuid.uuid4().hex[:8]
            image_name = f'Images/{unique_id}_{image_path}'
            # image.save(f'Images/{unique_id}_{image_path}')
            with open(image_name, "wb") as f:
                f.write(base64.b64decode(image_base64))
            return jsonify({"success": True,"image": image_base64, "image_name": f"{unique_id}_{image_path}"})
        else:
            
            img = Image.open(full_image_path).convert("RGBA")
            img = resize_to_supported(img)
            png_bytes = to_png_rgba_bytes(img)
            size = pick_size_for_aspect(*img.size)
            
            mask_image = Image.open(BytesIO(base64.b64decode(mask_image_b64)))
            mask_image = invert_mask(mask_image)
            mask_image = mask_image.convert("RGBA")
            mask = mask.resize(img.size, Image.LANCZOS)
            mask_bytes = to_png_rgba_bytes(mask)
            print(img.format, img.mode, img.size)
            print(mask_image.format, mask_image.mode,mask_image.size)
            
            image_generation_prompt = f"""All edits should be done within the mask area only.
            Do the following change
            {prompt}. 
            DO NOT change anything else except the mask area of the image."""
            image_generation_prompt = f"In the masked region, do the following: {prompt}. Keep Everything else the same, do not change anything about the rest of the image"
            print("Here2")
            result = client.images.edit(
                                        model="gpt-image-1",
                                        image=png_bytes,
                                        mask=mask_bytes,
                                        prompt=image_generation_prompt,
                                        quality = "high",
                                        input_fidelity = "high",
                                        size=size
                                    )
            image_base64 = result.data[0].b64_json
            unique_id = uuid.uuid4().hex[:8]
            image_name = f'Images/{unique_id}_{image_path}'
            # image.save(f'Images/{unique_id}_{image_path}')
            with open(image_name, "wb") as f:
                f.write(base64.b64decode(image_base64))
            return jsonify({"success": True, "image": image_base64, "image_name": f"{unique_id}_{image_path}"})

    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route('/image/caption', methods=['POST'])
def api_generate_caption():
    try:
        data = request.json
        image_path = data.get("image_name")
        full_image_path = os.path.join('Images', image_path)
        print(full_image_path)
        prompt = """Analyze the provided image and extract key information in the following categories. Provide focused descriptions:
    **Product & Branding:** Identify game titles, product names, logos, and promotional text. Note typography, positioning, and brand prominence.

    **Visual Design:** Document color palette, artistic style (realistic/cartoon/minimal), mood, and visual effects (gradients, lighting, textures).

    **Text & Language:** Transcribe all visible text, noting language, font styles, hierarchy, and key messaging.

    **Interactive Elements:** Highlight buttons, CTAs, and engagement prompts. Describe their visual treatment and intended actions.

    **Objects & Characters:** Describe prominent items, characters, and figures including appearance, positioning, and symbolic significance.

    **Theme & Composition:** Analyze overall genre, visual hierarchy, and how elements work together to convey the intended message.

    **Partnerships:** Note platform logos, developer credits, ratings, or collaborative branding elements

    **Size and Orientation:** Note the image size, resolution and orientation (portrait or landscape)


    Write in concise paragraphs focusing on essential details that provide actionable insights for marketers and content creators. 

    [IMPORTANT] - Caption must be concise but complete and comprehensive. Do not provide any non-caption relevant text. Give the caption directly. Ensure it is more than 100 words long.
    1. The caption includes all required elements in as few words as possible without sacrificing clarity. 
    2. Condense this detailed creative brief into a single caption suitable for generating embeddings in a vector database. 
    3. No marketing fluff, no adjectives beyond those describing visuals 
    4. DO not use markdown, punctuation tricks, or emphasis. 
    5. If unsure about including an element, include it anyway. Make it complete.
    """
        base64_image = encode_image(full_image_path)
        print(Image.open(full_image_path).size)
        if full_image_path.split('.')[-1] == 'jpg':
            response = client.chat.completions.create(
                model="gpt-4o",
                messages=[
                    {"role": "user", "content": [
                        {"type": "text", "text": prompt},
                        {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{base64_image}"}}
                    ]}
                ],
                max_tokens=1000
            )
        else:
            response = client.chat.completions.create(
                                                model="gpt-4o",
                                                messages=[
                                                    {
                                                        "role": "user",
                                                        "content": [
                                                            {"type": "text", "text": prompt},
                                                            {
                                                                "type": "image_url",
                                                                "image_url": {
                                                                    "url": f"data:image/png;base64,{base64_image}"
                                                                },
                                                            },
                                                        ],
                                                    }
                                                ],
                                                max_tokens=1000,
                                            )
        caption = response.choices[0].message.content
        print(caption)
        return jsonify({'success': True, 'caption': caption, 'image_name': image_path})
    except Exception as e:
        print(e)
        return jsonify({'success': False, 'error': str(e)}), 500

@app.route('/text/embeddings', methods=['POST'])
def api_generate_text_embeddings():
    try:
        data = request.json
        text = data.get('prompt',"Test string")
        print(text)
        response = client.embeddings.create(model="text-embedding-3-small",input=text)
        embeddings = response.data[0].embedding
        return jsonify({'success': True, 'embeddings': embeddings, 'dimension': len(embeddings)})
    except Exception as e:
        print(e)
        return jsonify({'success': False, 'error': str(e)}), 500

if __name__ == '__main__':
    app.run(debug=True, host='0.0.0.0', port=5002)





