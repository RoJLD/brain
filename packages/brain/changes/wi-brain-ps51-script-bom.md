section: Fixes

- `brain record check` warns of a record not archived yet whose text was read in another code page (« Ã© » for « é »), which a
  Windows PowerShell 5.1 script saved without a BOM writes (`wi-brain-ps51-script-bom`).
