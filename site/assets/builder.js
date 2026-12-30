// Turns the form into a command or a recipe. Nothing leaves the page.

const SCHEMA = "#:schema https://atacanymc.com.tr/skyline-3d/recipe.schema.json";

function quote(value) {
  const text = String(value);
  if (/^[\w.,:/@%+=-]+$/.test(text)) return text;
  if (!/["$`\\!]/.test(text)) return `"${text}"`;
  return `'${text.replaceAll("'", "'\\''")}'`;
}

export function fileName(place) {
  const plain = place.split(",")[0].replaceAll("ı", "i").normalize("NFKD").replace(/\p{M}/gu, "");
  return plain.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "").slice(0, 40) || "model";
}

export function command(options) {
  const flags = Object.entries(options).map(([key, value]) => (value === true ? `--${key}` : `--${key} ${quote(value)}`));
  const lines = ["skyline-3d build"];
  for (const flag of flags) {
    if (lines.at(-1).length + flag.length > 72) lines.push(" ");
    lines[lines.length - 1] += ` ${flag}`;
  }
  return lines.join(" \\\n");
}

export function recipe(options) {
  // A JSON string, number or boolean is also valid TOML.
  return [SCHEMA, ...Object.entries(options).map(([key, value]) => `${key} = ${JSON.stringify(value)}`)].join("\n");
}

export function modelOptions(form) {
  const name = fileName(form.place);
  const options = { place: form.place, radius: form.across / 2 };
  if (form.width !== 160) options["width-mm"] = form.width;
  if (form.shape !== "square") options.shape = form.shape;
  if (form.layers) options.layers = true;
  if (form.layers && form.palette !== "classic") options.palette = form.palette;
  if (form.terrain) options.terrain = true;
  if (form.frame) options.frame = true;
  if (form.frame && form.label) options.label = form.label;
  if (form.bed) Object.assign(options, { tiles: "auto", bed: form.bed });
  if (form.preview) options.preview = `${name}.html`;
  options.out = `${name}.${form.layers ? "3mf" : "stl"}`;
  return options;
}

function start(form) {
  const field = (name) => form.elements.namedItem(name);
  const output = document.getElementById("built");
  const hint = document.getElementById("built-hint");
  const problem = document.getElementById("built-problem");
  const update = () => {
    field("palette").disabled = !field("layers").checked;
    field("label").disabled = !field("frame").checked;
    const place = field("place").value.trim();
    field("place").setCustomValidity(place ? "" : form.dataset.empty);
    const wrong = [...form.elements].find((element) => element.willValidate && !element.validity.valid);
    problem.hidden = !wrong;
    problem.textContent = wrong ? `${wrong.labels[0].firstChild.textContent.trim()}: ${wrong.validity.patternMismatch ? wrong.title : wrong.validationMessage}` : "";
    if (wrong) return;
    const options = modelOptions({
      place,
      across: field("across").valueAsNumber,
      width: field("width").valueAsNumber,
      shape: field("shape").value,
      layers: field("layers").checked,
      palette: field("palette").value,
      terrain: field("terrain").checked,
      frame: field("frame").checked,
      label: field("label").value.trim(),
      bed: field("bed").value.trim(),
      preview: field("preview").checked,
    });
    const isRecipe = field("result").value === "recipe";
    output.textContent = isRecipe ? recipe(options) : command(options);
    const name = `${fileName(place)}.toml`;
    hint.textContent = isRecipe ? form.dataset.recipeHint.replaceAll("{file}", name) : form.dataset.commandHint;
  };
  form.addEventListener("input", update);
  form.addEventListener("submit", (event) => event.preventDefault());
  form.hidden = false;
  update();
}

if (globalThis.document) start(document.getElementById("builder-form"));
