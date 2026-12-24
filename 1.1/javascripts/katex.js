// Render the formulas of a page with KaTeX. The Markdown extension (pymdownx.arithmatex,
// generic) leaves each formula in an element of the class "arithmatex", between \( \)
// or \[ \]; nothing else of the page is read.
document$.subscribe(({ body }) => {
  body.querySelectorAll(".arithmatex").forEach((element) => {
    renderMathInElement(element, {
      delimiters: [
        { left: "\\(", right: "\\)", display: false },
        { left: "\\[", right: "\\]", display: true },
      ],
      throwOnError: false,
    })
  })
})
