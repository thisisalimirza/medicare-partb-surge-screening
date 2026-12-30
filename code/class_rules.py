"""Code-to-class rules for the Medicare Part B surge screen (as specified in the study's published CLASS_RULES).
First match wins. These lists are the study's definitions; they are reproduced here, not re-derived."""
import re

def category(code, drug_ind):
    """Step 1: HCPCS category, applied in order."""
    if re.fullmatch(r"\d{4}U", code):
        return "PLA lab (U)"
    if re.fullmatch(r"\d{4}M", code) or re.fullmatch(r"8\d{4}", code):
        return "Other lab"
    if re.fullmatch(r"Q4[1-3]\d\d", code) or re.fullmatch(r"A2\d{3}", code):
        return "Skin substitute product"
    if drug_ind == "Y":
        return "Drug (Part B, physician-billed)"
    if code[0] in "ABEKL":
        return "Supply/DME/other"
    return "Professional/procedural"

SERVICE_FAMILIES = [
    ("Extended ambulatory ECG monitoring", {f"9324{i}" for i in range(1, 9)}),
    ("Mobile cardiac telemetry and event monitoring", {"93224","93225","93226","93227","93228","93229","93268","93270","93271","93272"}),
    ("Remote physiologic monitoring", {"99453","99454","99457","99458","99091","99445"}),
    ("Remote therapeutic monitoring", {"98975","98976","98977","98978","98980","98981","98984","98985","98986"}),
    ("Chronic and principal care management", {"99487","99489","99490","99491","99439","99424","99425","99426","99427","99437","G0506","G0556","G0557","G0558"}),
    ("Skin-substitute application procedures", {str(x) for x in range(15271, 15279)}),
    ("Office/outpatient E/M visits", {"99202","99203","99204","99205","99211","99212","99213","99214","99215"}),
    ("Cardiac device remote interrogation", {"93294","93295","93296","93297","93298","G2066"}),
    ("Psychotherapy", {"90832","90834","90837","90838","90833","90836","90846","90847","90853"}),
]

DRUG_CLASSES = [
    ("Retinal intravitreal agents (anti-VEGF, complement)", ["aflibercept","ranibizumab","faricimab","brolucizumab","pegcetacoplan, intravitreal","avacincaptad"]),
    ("CAR-T cell therapies", ["autoleucel","cabtagene","tisagenlecleucel"]),
    ("Bispecific T-cell engagers", ["teclistamab","talquetamab","elranatamab","epcoritamab","glofitamab","mosunetuzumab","blinatumomab","tarlatamab","tebentafusp"]),
    ("Antibody-drug conjugates", ["vedotin","deruxtecan","govitecan","emtansine","ozogamicin","tesirine","mafodotin","soravtansine"]),
    ("Immune checkpoint inhibitors", ["pembrolizumab","nivolumab","atezolizumab","durvalumab","ipilimumab","cemiplimab","avelumab","dostarlimab","tremelimumab","retifanlimab","toripalimab","tislelizumab"]),
    ("Myeloma agents", ["daratumumab","carfilzomib","bortezomib","isatuximab","elotuzumab"]),
    ("Anti-amyloid antibodies", ["lecanemab","aducanumab","donanemab"]),
    ("Immune globulins", ["immune globulin","immune glob"]),
    ("Botulinum toxins", ["botulinumtoxin","toxina","toxinb"]),
    ("Bone/osteoporosis agents", ["denosumab","romosozumab","zoledronic","teriparatide","abaloparatide","ibandronate"]),
    ("Complement and FcRn inhibitors", ["eculizumab","ravulizumab","efgartigimod","rozanolixizumab","pegcetacoplan","sutimlimab"]),
    ("MS infusion therapies", ["ocrelizumab","natalizumab","ublituximab","alemtuzumab","ofatumumab"]),
    ("Respiratory biologics", ["omalizumab","mepolizumab","benralizumab","tezepelumab","reslizumab"]),
    ("Immunology biologics (TNF, IL, integrin, T-cell)", ["abatacept","infliximab","tocilizumab","golimumab","certolizumab","vedolizumab","ustekinumab","risankizumab","guselkumab","tildrakizumab","secukinumab","mirikizumab","sarilumab","anifrolumab","belimumab"]),
    ("Hematology (factors, ESAs, G-CSF, TPO)", ["factor","antihemophilic","emicizumab","luspatercept","romiplostim","epoetin","darbepoetin","filgrastim","efbemalenograstim","eflapegrastim"]),
    ("siRNA therapies", ["inclisiran","vutrisiran","patisiran","givosiran","lumasiran"]),
    ("Hormonal and somatostatin analogs", ["lanreotide","octreotide","leuprolide","degarelix","triptorelin","goserelin","fulvestrant"]),
    ("Vaccines", ["vaccine","vac ","sarscov2 vac","sarscv2 vac","toxoid"]),
    ("Radiopharmaceuticals and imaging agents", ["tc-99m","tc 99m","technetium","f-18","f18","fluorine","gallium","ga-68","lutetium","radium","flortaucipir","florbetapir","flutemetamol","florbetaben","piflufolastat","rubidium","contrast","gadolinium","regadenoson"]),
]

SKIN = "Skin substitute products"

def assign_class(code, desc, cat):
    """Step 2: class and stratum (skin / lab / other)."""
    if cat == "Skin substitute product":
        return SKIN, "skin"
    if cat == "PLA lab (U)":
        return "PLA proprietary lab tests (####U)", "lab"
    if cat == "Other lab":
        if code.endswith("M"):
            return "Multianalyte assays with algorithm (####M)", "lab"
        if code[:3] in ("811","812","813","814","815","816"):
            return "Molecular pathology and genomic panels (81xxx)", "lab"
        return "Other laboratory (8xxxx)", "lab"
    for name, codes in SERVICE_FAMILIES:
        if code in codes:
            return name, "other"
    d = str(desc).lower()
    if cat.startswith("Drug") or code[0] in "JQA9":
        for name, kws in DRUG_CLASSES:
            if any(k in d for k in kws):
                return name, "other"
    return f"{code} (unclassified, own class)", "other"

def is_single(cls):
    return str(cls).endswith("(unclassified, own class)")
