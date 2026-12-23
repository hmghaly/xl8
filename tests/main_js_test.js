// Run with: node tests/main_js_test.js (needs playwright and its Chromium)
// Drives the real main.js through table -> pop-up -> update -> export in a browser.
const assert = require("node:assert")
const path = require("node:path")
const { chromium } = require("playwright")

const EVIL = '<img src=x onerror="window.pwned=1"><script>window.pwned=1</script><svg onload=window.pwned=1>'
const PAIRS = [
  { src: EVIL, trg: EVIL },
  { src: 'Use <b>bold</b> if a < b & c &amp; d', trg: 'x </span> y' },
  { src: '<span title="خمسة" class="qa_matching sent0_item0 matched">five <span title="w" class="qa_warning sent0_item1">big</span></span> cats',
    trg: '<span title="five" class="qa_matching sent0_item0 mismatch">خمسة</span> قطط<br>نعم' },
  { src: '<span title="a" onclick="window.pwned=1" class="matched">x', trg: '<span title="t" class="matched fixed inset-0">y' },
]

;(async () => {
  const browser = await chromium.launch()
  const page = await browser.newPage()
  await page.setContent(`<div id="input_div"><button id="submit_btn"></button><p id="input_error"></p></div><div id="output_div" hidden><table id="bitext_table"></table></div>
    <button id="seg_pair_modal_btn"></button><div id="modal_src_seg"></div><div id="modal_trg_seg" contenteditable></div>
    <button id="export_modal_btn"></button><div id="modal_export_output" dir="rtl"></div>`)
  await page.evaluate(pairs => {
    window.$$ = id => document.getElementById(id)
    window.get_form_vals = async () => ({})
    window.post_data_async = async () => ({
      data: { src_lang: "en", trg_lang: "ar" },
      align_output: { alignment: pairs.map(p => ({ src: { text: p.src }, trg: { text: p.trg } })) },
    })
  }, PAIRS)
  await page.addScriptTag({ path: path.join(__dirname, "../assets/js/main.js") })
  await page.evaluate(() => submit_analyze())

  const cell = (row, col) => page.locator("#bitext_table tr").nth(row).locator("td").nth(col)
  const html = loc => loc.evaluate(el => el.innerHTML)
  const text = loc => loc.evaluate(el => el.textContent)

  // HTML in a segment is shown exactly as typed
  assert.equal(await text(cell(0, 0)), EVIL)
  assert.equal(await text(cell(1, 0)), PAIRS[1].src)
  assert.equal(await text(cell(1, 1)), PAIRS[1].trg)

  // Highlights, tooltips, line breaks and direction are kept
  assert.equal(await html(cell(2, 0)), PAIRS[2].src)
  assert.equal(await html(cell(2, 1)), PAIRS[2].trg)
  assert.equal(await cell(2, 1).getAttribute("dir"), "rtl")
  assert.equal(await cell(2, 0).getAttribute("dir"), null)

  // Look-alike highlights get no extra attributes or classes
  assert.deepEqual(await cell(3, 0).locator("span").evaluate(el => [el.getAttributeNames(), el.title, el.textContent]),
    [["title", "class"], 'a" onclick="window.pwned=1', "x"])
  assert.equal(await html(cell(3, 1)), '<span title="t" class="matched">y</span>')

  // Pop-up, edit and update
  await cell(0, 1).evaluate(el => el.click())
  assert.equal(await text(page.locator("#modal_src_seg")), EVIL)
  assert.equal(await text(page.locator("#modal_trg_seg")), EVIL)
  await cell(2, 1).evaluate(el => el.click())
  assert.equal(await html(page.locator("#modal_trg_seg")), PAIRS[2].trg)
  await page.evaluate(() => { $$("modal_trg_seg").append(" <i>edit</i>"); update_trg_seg() })
  assert.equal(await html(cell(2, 1)), PAIRS[2].trg + " &lt;i&gt;edit&lt;/i&gt;")

  // Export keeps every target segment, and the table is left intact
  await page.evaluate(() => export_output())
  const out = page.locator("#modal_export_output")
  assert.equal(await text(out), [EVIL, PAIRS[1].trg, "خمسة قططنعم <i>edit</i>", "y", ""].join(" "))
  assert.equal(await out.locator(".mismatch").count(), 1)
  assert.equal(await text(cell(0, 1)), EVIL)

  await page.waitForTimeout(300)
  assert.equal(await page.evaluate(() => window.pwned), undefined)
  assert.equal(await page.locator("img, svg, #bitext_table script").count(), 0)
  await browser.close()
  console.log("main.js tests passed")
})().catch(e => { console.error(e); process.exit(1) })
