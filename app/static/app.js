const $ = (selector) => document.querySelector(selector);
const esc = (value) => String(value ?? "—").replace(/[&<>"']/g, (c) => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const money = (value) => value == null ? "Not provided" : `₹${Number(value).toLocaleString("en-IN")}`;
async function api(url, options = {}) {
  const response = await fetch(url, options);
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(data.error || `Request failed (${response.status})`);
  return data;
}
function toast(message) { const el=$("#toast"); el.textContent=message; el.classList.add("show"); setTimeout(()=>el.classList.remove("show"),3200); }
function statusLabel(value) { return (value || "unknown").replaceAll("_", " "); }

async function loadDashboard() {
  const data = await api("/api/dashboard");
  const llm=data.llm||{};
  const metrics = [["Total claims",data.total_claims,"All submitted claims"],["Pending review",data.pending_reviews,"Awaiting a reviewer"],["Approved",data.approved,"Human decision"],["Rejected",data.rejected,"Human decision"],["More documents",data.documents_requested,"Requested by reviewer"],["Gemini calls",llm.calls||0,"This server session"],["API failures",llm.failures||0,"This server session"],["Tokens used",(llm.input_tokens||0)+(llm.output_tokens||0),"Reported by Gemini"]];
  $("#overview").innerHTML = metrics.map(([label,value,hint])=>`<article class="metric"><div class="metric-label">${label}</div><div class="metric-value">${value}</div><div class="metric-hint">${hint}</div></article>`).join("");
  const list=$("#claim-list");
  list.innerHTML=data.claims.length ? data.claims.map(c=>`<div class="claim-row" data-id="${c.id}"><div><span class="claim-num">${esc(c.claim_number)}</span><span class="claim-sub">${esc(c.claimant_name)}</span></div><span>${esc(c.incident_type)}</span><span class="status ${esc(c.status)}">${esc(statusLabel(c.status))}</span><span class="claim-date muted">${esc((c.created_at||"").slice(0,10))}</span></div>`).join("") : `<div class="muted">No claims yet. Create one above to begin.</div>`;
  list.querySelectorAll(".claim-row").forEach(row=>row.addEventListener("click",()=>openClaim(row.dataset.id)));
}

async function openClaim(id) {
  try {
    const c=await api(`/api/claims/${id}`); const box=$("#claim-detail");
    $("#detail-title").textContent=`${c.claim_number} · ${c.claimant_name || "Claimant not provided"}`;
    const fields=[["Policy number",c.policy_number],["Incident",c.incident_type],["Incident date",c.incident_date],["Requested amount",money(c.requested_amount)],["Description",c.description],["Status",statusLabel(c.status)]];
    const docs=(c.documents||[]).map(d=>`<span class="status">${esc(d.filename)}</span>`).join(" ") || `<span class="muted">No claim documents uploaded.</span>`;
    const evidence=c.assessment?.policy_evidence||[];
    const citations=evidence.map(e=>`<article class="evidence-card"><small>${esc(e.document)} · Page ${e.page} · Match ${(e.score*100).toFixed(0)}%</small>${esc(e.text)}</article>`).join("") || `<p class="muted">No policy excerpts attached yet.</p>`;
    const audit=(c.audit||[]).map(a=>`<div class="claim-sub">${esc(a.created_at)} · ${esc(statusLabel(a.event))}${a.details?.tool?` · ${esc(a.details.tool)}`:""}${a.details?.decision?` · ${esc(a.details.decision)} by ${esc(a.details.reviewer)}`:""}</div>`).join("") || `<span class="muted">No activity yet.</span>`;
    const assessment=c.assessment?`<div class="assessment-box"><strong>Preliminary assessment · human review required</strong><p>${esc(c.assessment.summary)}</p><p><b>Review reasons:</b> ${esc((c.assessment.review_reasons||[]).join("; ")||"Reviewer to assess against the policy.")}</p><p><b>Possible missing documents:</b> ${esc((c.assessment.missing_documents||[]).join(", ")||"None identified by this check")}</p></div>`:`<p class="muted">No AI assessment yet. Upload claim documents and run analysis.</p>`;
    const review=c.assessment?`<h3>Human review</h3><form id="review-form" class="review-form"><input name="reviewer" required placeholder="Reviewer name"><select name="decision" required><option value="">Choose a decision</option><option value="approved">Approve preliminary assessment</option><option value="rejected">Reject preliminary assessment</option><option value="documents_requested">Request more documents</option></select><textarea name="note" rows="2" placeholder="Review note or requested documents"></textarea><button class="primary">Save human decision</button></form>`:"";
    box.innerHTML=`<div class="detail-grid">${fields.map(([k,v])=>`<div class="detail-item"><small>${k}</small><strong>${esc(v)}</strong></div>`).join("")}</div><h3>Claim documents</h3><div class="upload-box"><div>${docs}</div><form id="claim-doc-form"><input type="hidden" name="claim_id" value="${c.id}"><input name="file" type="file" accept="application/pdf,.pdf" required><button class="secondary">Upload claim PDF</button></form></div><div style="display:flex;gap:9px;margin:14px 0"><button class="primary" id="analyze-btn">Run AI assessment</button><span class="form-message">AI result is always preliminary.</span></div>${assessment}<h3>Supporting policy clauses</h3>${citations}<h3 style="margin-top:18px">Review history</h3>${(c.reviews||[]).map(r=>`<div class="evidence-card"><b>${esc(statusLabel(r.decision))}</b> by ${esc(r.reviewer)} · ${esc(r.created_at)}<br>${esc(r.note)}</div>`).join("")||"<span class='muted'>No reviewer decision yet.</span>"}<h3 style="margin-top:18px">Audit trail</h3>${audit}${review}`;
    $("#detail").classList.remove("hidden"); $("#detail").scrollIntoView({behavior:"smooth"});
    $("#analyze-btn")?.addEventListener("click",async()=>{const b=$("#analyze-btn");b.disabled=true;b.textContent="Running workflow…";try{const result=await api(`/api/claims/${id}/analyze`,{method:"POST"});toast(`Assessment completed in ${result.duration_ms} ms`);await loadDashboard();await openClaim(id)}catch(e){toast(e.message)}finally{b.disabled=false;b.textContent="Run AI assessment"}});
    $("#claim-doc-form")?.addEventListener("submit",async(e)=>{e.preventDefault();const form=e.currentTarget;const body=new FormData(form);body.append("document_type","claim");try{await api("/api/documents/upload",{method:"POST",body});toast("Claim document uploaded");await openClaim(id)}catch(err){toast(err.message)}});
    $("#review-form")?.addEventListener("submit",async(e)=>{e.preventDefault();const f=new FormData(e.currentTarget);try{await api(`/api/claims/${id}/review`,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(Object.fromEntries(f))});toast("Human review saved");await loadDashboard();await openClaim(id)}catch(err){toast(err.message)}});
  } catch(e) { toast(e.message); }
}

$("#claim-form").addEventListener("submit", async (e) => {
    e.preventDefault();

    const form = e.currentTarget;

    const data = Object.fromEntries(new FormData(form));

    if (!data.requested_amount) {
        data.requested_amount = null;
    }

    try {
        const result = await api("/api/claims", {
            method: "POST",
            headers: {
                "Content-Type": "application/json"
            },
            body: JSON.stringify(data)
        });

        form.reset();

        $("#intake-message").textContent =
            `Claim created · ID ${result.claim_id}`;

        await loadDashboard();
        await openClaim(result.claim_id);

    } catch (err) {
        $("#intake-message").textContent = err.message;
    }
});
$("#policy-form").addEventListener("submit",async(e)=>{e.preventDefault();const f=new FormData(e.currentTarget);f.append("document_type","policy");try{const result=await api("/api/documents/upload",{method:"POST",body:f});$("#policy-message").textContent=`Indexed ${result.indexed_chunks} policy sections.`;toast("Policy indexed for search") }catch(err){$("#policy-message").textContent=err.message}});
$("#question-form").addEventListener("submit",async(e)=>{e.preventDefault();const q=new FormData(e.currentTarget).get("question");$("#answer").textContent="Searching indexed policy pages…";try{const result=await api("/api/policy/ask",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({question:q})});$("#answer").innerHTML=`${esc(result.answer)}${(result.sources||[]).map(s=>`<div class="source">Source: ${esc(s.document)}, page ${s.page}</div>`).join("")}`}catch(err){$("#answer").textContent=err.message}});
$("#refresh").addEventListener("click",()=>loadDashboard().catch(e=>toast(e.message)));
$("#close-detail").addEventListener("click",()=>$("#detail").classList.add("hidden"));
loadDashboard().catch(e=>toast(e.message));
