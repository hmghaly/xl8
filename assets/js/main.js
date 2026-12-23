function init(){
	console.log("Hello")
}

// The server marks up segments with only these tags (see qa_matches2tags in qa_utils.py)
// and does not escape the text around them, so everything else is shown as plain text
const seg_tag_regex=/<span title="([^<]*?)" class="([\w\- ]*)">|<\/span>|<br>/g
const seg_class_regex=/^(qa_\w+|matched|mismatch|sent\d+_item\d+)$/

function render_segment(el,seg_text){
  el.replaceChildren()
  let cur_parent=el
  let last_i=0
  const add_text=(text0)=>{ if (text0) cur_parent.append(text0) }
  for (const m0 of seg_text.matchAll(seg_tag_regex)){
    const tag0=m0[0]
    if (tag0=="</span>" && cur_parent===el) continue // no open highlight: keep it as text
    add_text(seg_text.slice(last_i,m0.index))
    last_i=m0.index+tag0.length
    if (tag0=="</span>") cur_parent=cur_parent.parentNode
    else if (tag0=="<br>") cur_parent.append(document.createElement("br"))
    else {
      const span0=document.createElement("span")
      span0.title=m0[1]
      span0.className=m0[2].split(" ").filter(c=>seg_class_regex.test(c)).join(" ")
      cur_parent.append(span0)
      cur_parent=span0
    }
  }
  add_text(seg_text.slice(last_i))
}

// Copy already rendered content without turning it into HTML text and back
function copy_content(from_el,to_el){
  to_el.replaceChildren(...from_el.cloneNode(true).childNodes)
}

//only send the fields of the open tab, so text left in another tab is not analyzed instead
function keep_open_tab_fields(form_dict){
  for (tab_panel of document.querySelectorAll("#default-tab-content [role='tabpanel']")){
    if (!tab_panel.classList.contains("hidden")) continue
    for (field0 of tab_panel.querySelectorAll(".lang_input_form")) delete form_dict[field0.name]
  }
  return form_dict
}

function show_input_error(msg){
  $$("input_error").textContent=msg
  $$("input_error").hidden=(msg=="")
}

async function submit_analyze(){
  show_input_error("")
  for (file_el of document.querySelectorAll("#file_input_div:not(.hidden) input[type='file']")){
    if (file_el.files.length>0 && file_el.files[0].size>10*1024*1024) {
      show_input_error(file_el.files[0].name+" is too large. The limit is 10 MB.")
      return
    }
  }
  submit_btn=$$("submit_btn")
  submit_btn.disabled=true
  submit_btn.textContent="Analyzing..."
  try {
    lang_form_dict=keep_open_tab_fields(await get_form_vals("lang_input_form"))
    res=await post_data_async("align_api",lang_form_dict)
  } catch (err) {
    console.error(err)
    show_input_error("The analysis could not be completed. Please try again.")
    return
  } finally {
    submit_btn.disabled=false
    submit_btn.textContent="Submit"
  }
  if (!res["align_output"]) {
    show_input_error(res["input_error"] || (res["error_string"] ? "The analysis could not be completed." : "Please fill in both the source and the target."))
    return
  }
  $$("output_div").hidden=false;
  $$("input_div").hidden=true;
  //populate table
  cur_table=$$("bitext_table")
  cur_table.innerHTML=""
  notice0=res["error_string"] || res["notice"]
  if (notice0) {
    let caption0=cur_table.createCaption()
    caption0.className="m-2 p-2 bg-yellow-50 text-sm"
    caption0.textContent=notice0
  }
  align_output=res["align_output"] || {}
  aligned_pairs=align_output["alignment"] || []

  res_input_data=res["data"] || {}
  src_lang=res_input_data["src_lang"] || "en"
  trg_lang=res_input_data["trg_lang"] || "ar"

  counter0=0

  for (it0 of aligned_pairs){
    counter0+=1
    console.log(it0)
    var row = cur_table.insertRow(-1);
    row.className="odd:bg-white even:bg-sky-50"

    row.onclick=open_seg_pair

    // Insert new cells (<td> elements) at the 1st and 2nd position of the "new" <tr> element:
    var cell1 = row.insertCell(0);
    var cell2 = row.insertCell(1);
    
    if (src_lang=="ar") {
      cell1.style.textAlign = "right";
      cell1.dir = 'rtl'
    } 
    if (trg_lang=="ar") {
      cell2.style.textAlign = "right";
      cell2.dir = 'rtl'
    } 

    cell1.setAttribute("name", "src_cell")
    cell2.setAttribute("name", "trg_cell")

    cell2.setAttribute("id", "trg_"+counter0)
    cell2.contentEditable=true;


    // Add some text to the new cells:
    cur_src=it0["src"] || {}
    cur_trg=it0["trg"] || {}
    src_ids=cur_src["ids"] || []
    trg_ids=cur_trg["ids"] || []
    render_segment(cell1, cur_src["text"] || "")
    render_segment(cell2, cur_trg["text"] || " ")

    cell1.className="p-2"
    cell2.className="trg_segs p-2"

  }

}


function back2input(){
  $$("output_div").hidden=true;
  $$("input_div").hidden=false;

}

function open_seg_pair(evt){
  console.log(evt)
  evt_trg0=evt.currentTarget
  //src_cell = trg0.getElementsByName("src_cell");
  //trg_cell = trg0.getElementsByName("trg_cell");
  let src_cells = evt_trg0.querySelector("[name='src_cell']");
  let trg_cells = evt_trg0.querySelector("[name='trg_cell']");
  console.log(src_cells.innerHTML)
  console.log(trg_cells.innerHTML)
  //jQuery.noConflict(); 
  //$('#seg_pair_modal').modal('show');
  $$("seg_pair_modal_btn").click()

  copy_content(src_cells,$$("modal_src_seg"))
  copy_content(trg_cells,$$("modal_trg_seg"))
  $$("modal_trg_seg").dataset.trg=trg_cells.id

  //console.log(trg_cell)

}

function update_trg_seg(obj0){

  console.log(obj0)
  modal_trg_seg_el=$$("modal_trg_seg")
  corr_table_trg_el_id=modal_trg_seg_el.dataset.trg || ""
  console.log(modal_trg_seg_el)
  console.log(corr_table_trg_el_id)
  copy_content(modal_trg_seg_el,$$(corr_table_trg_el_id))

}


function export_output(){
  $$("export_modal_btn").click()  
  trg_segs=document.getElementsByClassName("trg_segs")
  modal_export_output.replaceChildren()
  for (it0 of trg_segs) modal_export_output.append(...it0.cloneNode(true).childNodes, " ")
}

async function exported2clipboard(){
  copy_btn=$$("copy_btn")
  export_text=$$("modal_export_output").innerText.trim()
  copied=false
  try {
    await navigator.clipboard.writeText(export_text)
    copied=true
  } catch (err) {
    //browsers only offer navigator.clipboard on https or localhost
    copied=copy_with_selection(export_text)
  }
  copy_btn.textContent=copied ? "Copied" : "Copy failed"
  setTimeout(function(){copy_btn.textContent="Copy to Clipboard"},2000)
}

function copy_with_selection(text){
  tmp_el=document.createElement("textarea")
  tmp_el.value=text
  tmp_el.style.position="fixed"
  tmp_el.style.opacity="0"
  $$("export_modal").appendChild(tmp_el) //inside the window, which keeps the keyboard focus
  tmp_el.select()
  try { return document.execCommand("copy") }
  catch (err) { return false }
  finally { tmp_el.remove() }
}
