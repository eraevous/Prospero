// Format caller-supplied pairs on one symmetric scale. Missing values stay missing.
// The signed text, before and after values, and scenario label survive without CSS.
globalThis.ProsperoBrief = (() => {
  const escape = value => String(value).replace(/[&<>"']/g, c => ({
    '&':'&amp;', '<':'&lt;', '>':'&gt;', '"':'&quot;', "'":'&#39;'
  })[c]);
  function comparison(rows, {caption, before, after, change, format=String}) {
    const changes = rows.map(row => Number.isFinite(row.before) && Number.isFinite(row.after)
      ? row.after - row.before : null);
    const max = Math.max(0, ...changes.map(value => Math.abs(value ?? 0)));
    const value = n => Number.isFinite(n) ? escape(format(n)) : '—';
    const body = rows.map((row, i) => {
      const d = changes[i], span = d === null || max === 0 ? 0 : d / max;
      const signed = d === null ? '—' : (d < 0 ? '−' : d > 0 ? '+' : '') + value(Math.abs(d));
      const evidence = row.conditional ? 'conditional' : 'observed';
      const bar = '<span aria-hidden="true" class="pr-axis"><i style="left:'+
        (50 + Math.min(0,span)*50)+'%;width:'+Math.abs(span)*50+'%"></i></span>';
      return '<tr data-evidence="'+evidence+'" data-span="'+span+'"><th scope="row">'+escape(row.label)+
        '</th><td>'+value(row.before)+'</td><td>'+value(row.after)+'</td><td><strong>'+signed+'</strong>'+
        (d===null?'':bar)+'</td></tr>';
    }).join('');
    return '<div class="pr-comparison"><table><caption>'+escape(caption)+'</caption><thead><tr><th scope="col"></th>'+
      [before,after,change].map(text=>'<th scope="col">'+escape(text)+'</th>').join('')+
      '</tr></thead><tbody>'+body+'</tbody></table></div>';
  }
  return {comparison};
})();
