// The page around the demo names its language and its light in the address of the frame: /app/?language=uz&theme=dark
// This small file runs before anything is painted, so that nothing is ever seen in the wrong light.
{
  const html = document.documentElement, asked = new URLSearchParams(location.search);
  if (["en", "ru", "uz"].includes(asked.get("language"))) html.lang = asked.get("language");
  if (["light", "dark"].includes(asked.get("theme"))) html.dataset.theme = asked.get("theme");
}
