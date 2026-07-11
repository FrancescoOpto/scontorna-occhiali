import io
import zipfile
import streamlit as st
from PIL import Image
from rembg import remove, new_session

CANVAS_W = 800
CANVAS_H = 973
PADDING_PCT = 0.06
MODEL_NAME = "isnet-general-use"

st.set_page_config(page_title="Scontorna Occhiali - Ottica Curci", page_icon="👓")


@st.cache_resource
def get_session():
    return new_session(MODEL_NAME)


def process_image(input_bytes: bytes) -> bytes:
    result_bytes = remove(input_bytes, session=get_session())
    cutout = Image.open(io.BytesIO(result_bytes)).convert("RGBA")

    alpha = cutout.split()[-1]
    bbox = alpha.getbbox()
    if bbox is None:
        raise ValueError("Nessun soggetto rilevato nell'immagine")
    cutout_cropped = cutout.crop(bbox)

    usable_w = CANVAS_W * (1 - 2 * PADDING_PCT)
    usable_h = CANVAS_H * (1 - 2 * PADDING_PCT)
    obj_w, obj_h = cutout_cropped.size
    scale = min(usable_w / obj_w, usable_h / obj_h)
    new_w = max(1, round(obj_w * scale))
    new_h = max(1, round(obj_h * scale))
    cutout_resized = cutout_cropped.resize((new_w, new_h), Image.LANCZOS)

    canvas = Image.new("RGBA", (CANVAS_W, CANVAS_H), (255, 255, 255, 255))
    paste_x = (CANVAS_W - new_w) // 2
    paste_y = (CANVAS_H - new_h) // 2
    canvas.paste(cutout_resized, (paste_x, paste_y), cutout_resized)

    final = canvas.convert("RGB")
    out = io.BytesIO()
    final.save(out, "JPEG", quality=95)
    return out.getvalue()


st.title("👓 Scontorna Occhiali")
st.caption("Ottica Curci — trascina una o più foto, ottieni immagini pronte per il sito (800×973px, sfondo bianco)")

uploaded_files = st.file_uploader(
    "Trascina qui le foto (o clicca per selezionarle)",
    type=["jpg", "jpeg", "png", "webp", "bmp"],
    accept_multiple_files=True,
)

if uploaded_files:
    results = {}
    progress = st.progress(0, text="Elaborazione in corso...")

    for i, uploaded_file in enumerate(uploaded_files):
        try:
            output_bytes = process_image(uploaded_file.read())
            out_name = uploaded_file.name.rsplit(".", 1)[0] + ".jpg"
            results[out_name] = output_bytes
        except Exception as e:
            st.error(f"Errore su {uploaded_file.name}: {e}")
        progress.progress((i + 1) / len(uploaded_files), text=f"Elaborate {i+1}/{len(uploaded_files)}")

    progress.empty()

    if results:
        st.success(f"Fatto! {len(results)} immagine/i pronte.")

        cols = st.columns(min(3, len(results)))
        for i, (name, data) in enumerate(results.items()):
            with cols[i % len(cols)]:
                st.image(data, caption=name, use_container_width=True)
                st.download_button("Scarica", data=data, file_name=name, mime="image/jpeg", key=f"dl_{name}")

        if len(results) > 1:
            zip_buffer = io.BytesIO()
            with zipfile.ZipFile(zip_buffer, "w") as zf:
                for name, data in results.items():
                    zf.writestr(name, data)
            st.download_button(
                "📦 Scarica tutte (ZIP)",
                data=zip_buffer.getvalue(),
                file_name="occhiali_scontornati.zip",
                mime="application/zip",
            )
