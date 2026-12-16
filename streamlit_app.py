import gc
import io
import zipfile

import streamlit as st
from PIL import Image, ImageOps
from rembg import remove, new_session

CANVAS_W = 800
CANVAS_H = 973
PADDING_PCT = 0.06
MODEL_NAME = "isnet-general-use"
MAX_INPUT_DIM = 1600  # il canvas finale è 800x973: oltre questa dimensione si spreca solo RAM
MAX_FILES_WARN = 12

st.set_page_config(page_title="Scontorna Occhiali - Ottica Curci", page_icon="👓")


@st.cache_resource
def get_session():
    return new_session(MODEL_NAME)


def downscale(img: Image.Image, max_dim: int = MAX_INPUT_DIM) -> Image.Image:
    w, h = img.size
    if max(w, h) <= max_dim:
        return img
    scale = max_dim / max(w, h)
    return img.resize((max(1, round(w * scale)), max(1, round(h * scale))), Image.LANCZOS)


def process_image(input_bytes: bytes) -> bytes:
    src = Image.open(io.BytesIO(input_bytes))
    src = ImageOps.exif_transpose(src).convert("RGB")  # rispetta la rotazione delle foto da telefono
    src = downscale(src)
    buf = io.BytesIO()
    src.save(buf, "PNG")

    result_bytes = remove(buf.getvalue(), session=get_session())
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
    result = out.getvalue()

    del src, buf, result_bytes, cutout, alpha, cutout_cropped, cutout_resized, canvas, final, out
    gc.collect()
    return result


# Cache dei risultati nella sessione: senza questa, ogni click (es. "Scarica")
# fa ripartire lo script e rielabora TUTTE le foto da capo.
if "results" not in st.session_state:
    st.session_state["results"] = {}
if "errors" not in st.session_state:
    st.session_state["errors"] = {}

st.title("👓 Scontorna Occhiali")
st.caption("Ottica Curci — trascina una o più foto, ottieni immagini pronte per il sito (800×973px, sfondo bianco)")

uploaded_files = st.file_uploader(
    "Trascina qui le foto (o clicca per selezionarle)",
    type=["jpg", "jpeg", "png", "webp", "bmp"],
    accept_multiple_files=True,
)

if uploaded_files:
    if len(uploaded_files) > MAX_FILES_WARN:
        st.warning(
            f"Hai caricato {len(uploaded_files)} foto insieme. Con più di {MAX_FILES_WARN} "
            "può saturare la memoria: se l'app si interrompe, caricale a gruppi più piccoli."
        )

    current_keys = {}
    to_process = []
    for f in uploaded_files:
        key = f"{f.name}|{f.size}"
        current_keys[key] = f
        if key not in st.session_state["results"] and key not in st.session_state["errors"]:
            to_process.append((key, f))

    if to_process:
        progress = st.progress(0, text="Elaborazione in corso...")
        for i, (key, f) in enumerate(to_process):
            try:
                st.session_state["results"][key] = process_image(f.getvalue())
            except Exception as e:
                st.session_state["errors"][key] = f"Errore su {f.name}: {e}"
            progress.progress((i + 1) / len(to_process), text=f"Elaborate {i+1}/{len(to_process)}")
        progress.empty()

    # tieni in memoria solo le foto attualmente caricate
    for store in (st.session_state["results"], st.session_state["errors"]):
        for k in list(store.keys()):
            if k not in current_keys:
                del store[k]

    for msg in st.session_state["errors"].values():
        st.error(msg)

    results = {}
    for key, data in st.session_state["results"].items():
        name = key.split("|")[0].rsplit(".", 1)[0] + ".jpg"
        results[name] = data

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
else:
    st.session_state["results"].clear()
    st.session_state["errors"].clear()
