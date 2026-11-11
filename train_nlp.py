import spacy
from spacy.training import Example
import random
import re
import warnings
import os

warnings.filterwarnings("ignore")
HERE = os.path.dirname(os.path.abspath(__file__))

def build_data(text, entity_pairs):
    """
    Fungsi Auto-Indexer: Mencari indeks karakter (start, end) secara otomatis
    berdasarkan teks entitas yang diberikan, mencegah error perhitungan manual.
    """
    entities = []
    for ent_text, label in entity_pairs:
        match = re.search(re.escape(ent_text), text, re.IGNORECASE)
        if match:
            overlap = False
            for existing in entities:
                if (match.start() < existing[1]) and (match.end() > existing[0]):
                    overlap = True
                    break
            if not overlap:
                entities.append((match.start(), match.end(), label))
        else:
            print(f"⚠️ Peringatan: Teks '{ent_text}' tidak cocok di kalimat: '{text}'")
    return (text, {"entities": entities})

RAW_DATA = [
    # --- KELOMPOK 1: FORMAL LENGKAP ---
    ("Tolong plotkan jadwal Siti Aminah nip 198604122010012008 mapel Matematika di kelas VII A selama 2 JP", [("Siti Aminah", "GURU"), ("198604122010012008", "NIP"), ("Matematika", "MAPEL"), ("VII A", "KELAS"), ("2", "JUMLAH_JAM")]),
    ("Masukkan jadwal Bapak Anton 123456789012345678 pelajaran IPA untuk kelas VIII B sebanyak 3 jam", [("Bapak Anton", "GURU"), ("123456789012345678", "NIP"), ("IPA", "MAPEL"), ("VIII B", "KELAS"), ("3", "JUMLAH_JAM")]),
    ("Mohon jadwalkan Budi Santoso NIP 198705152011021003 mapel IPS di kelas IX C 4 jp", [("Budi Santoso", "GURU"), ("198705152011021003", "NIP"), ("IPS", "MAPEL"), ("IX C", "KELAS"), ("4", "JUMLAH_JAM")]),
    ("Tolong input jadwal ibu Rina 199001012015042001 Bahasa Inggris kelas VII E 2 jam", [("ibu Rina", "GURU"), ("199001012015042001", "NIP"), ("Bahasa Inggris", "MAPEL"), ("VII E", "KELAS"), ("2", "JUMLAH_JAM")]),
    ("Update jadwal mengajar Joko Widodo 197001011995031002 pelajaran TIK di kelas VIII A 2 JP", [("Joko Widodo", "GURU"), ("197001011995031002", "NIP"), ("TIK", "MAPEL"), ("VIII A", "KELAS"), ("2", "JUMLAH_JAM")]),
    ("Plot jadwal untuk PAI kelas IX E guru pak maman 196504121990011001 3 jam pelajaran", [("PAI", "MAPEL"), ("IX E", "KELAS"), ("pak maman", "GURU"), ("196504121990011001", "NIP"), ("3", "JUMLAH_JAM")]),
    ("Tolong jadwalkan PJOK untuk kelas VII C guru pak yanto 198002022005011003 sebanyak 3 jp", [("PJOK", "MAPEL"), ("VII C", "KELAS"), ("pak yanto", "GURU"), ("198002022005011003", "NIP"), ("3", "JUMLAH_JAM")]),
    ("Jadwal Bahasa Indonesia kelas VIII D guru bu nina 198203032008012004 selama 6 jam", [("Bahasa Indonesia", "MAPEL"), ("VIII D", "KELAS"), ("bu nina", "GURU"), ("198203032008012004", "NIP"), ("6", "JUMLAH_JAM")]),
    ("Tolong plot jadwal Pendidikan Pancasila kelas IX B guru pak deni 197501012000031005 sebanyak 3 jp", [("Pendidikan Pancasila", "MAPEL"), ("IX B", "KELAS"), ("pak deni", "GURU"), ("197501012000031005", "NIP"), ("3", "JUMLAH_JAM")]),
    ("Masukkan jadwal Bahasa Sunda kelas VII D guru bu sari 198804042010012006 selama 2 jam", [("Bahasa Sunda", "MAPEL"), ("VII D", "KELAS"), ("bu sari", "GURU"), ("198804042010012006", "NIP"), ("2", "JUMLAH_JAM")]),
    ("Jadwal Seni Musik kelas VIII E guru pak dodi 198505052009021007 sebanyak 3 jp", [("Seni Musik", "MAPEL"), ("VIII E", "KELAS"), ("pak dodi", "GURU"), ("198505052009021007", "NIP"), ("3", "JUMLAH_JAM")]),
    ("Tolong input jadwal TIK kelas IX A guru bu lina 199206062015032008 selama 2 jam", [("TIK", "MAPEL"), ("IX A", "KELAS"), ("bu lina", "GURU"), ("199206062015032008", "NIP"), ("2", "JUMLAH_JAM")]),
    ("Plot jadwal Matematika kelas VII B guru pak anton 198107072005011009 sebanyak 5 jp", [("Matematika", "MAPEL"), ("VII B", "KELAS"), ("pak anton", "GURU"), ("198107072005011009", "NIP"), ("5", "JUMLAH_JAM")]),
    ("Masukkan jadwal IPA kelas VIII C guru bu rini 198408082008042010 selama 5 jam", [("IPA", "MAPEL"), ("VIII C", "KELAS"), ("bu rini", "GURU"), ("198408082008042010", "NIP"), ("5", "JUMLAH_JAM")]),
    ("Jadwal IPS kelas IX D guru pak agus 197909092003121011 sebanyak 4 jp", [("IPS", "MAPEL"), ("IX D", "KELAS"), ("pak agus", "GURU"), ("197909092003121011", "NIP"), ("4", "JUMLAH_JAM")]),

    # --- KELOMPOK 2: BAHASA SANTAI & SINGKATAN ---
    ("masukin mtk 7a buat anton 123456789 2jam", [("mtk", "MAPEL"), ("7a", "KELAS"), ("anton", "GURU"), ("123456789", "NIP"), ("2", "JUMLAH_JAM")]),
    ("jadwalin bu siti 198604122010012008 b.indo kls 8d 3jp", [("bu siti", "GURU"), ("198604122010012008", "NIP"), ("b.indo", "MAPEL"), ("8d", "KELAS"), ("3", "JUMLAH_JAM")]),
    ("tolong plot pjok buat 9e guru pak budi 198705152011021003 2 jam", [("pjok", "MAPEL"), ("9e", "KELAS"), ("pak budi", "GURU"), ("198705152011021003", "NIP"), ("2", "JUMLAH_JAM")]),
    ("ipa 8-a anton 123456789 2 jp", [("ipa", "MAPEL"), ("8-a", "KELAS"), ("anton", "GURU"), ("123456789", "NIP"), ("2", "JUMLAH_JAM")]),
    ("pancasila 7e 199001012015042001 2jam", [("pancasila", "MAPEL"), ("7e", "KELAS"), ("199001012015042001", "NIP"), ("2", "JUMLAH_JAM")]),
    ("plot ips 9-b nip 123456789 3 jam", [("ips", "MAPEL"), ("9-b", "KELAS"), ("123456789", "NIP"), ("3", "JUMLAH_JAM")]),
    ("jadwal pai 7c buat bu siti 198604122010012008 3jp", [("pai", "MAPEL"), ("7c", "KELAS"), ("bu siti", "GURU"), ("198604122010012008", "NIP"), ("3", "JUMLAH_JAM")]),
    ("b.inggris kelas 8 c pak budi 198705152011021003 4 jam", [("b.inggris", "MAPEL"), ("8 c", "KELAS"), ("pak budi", "GURU"), ("198705152011021003", "NIP"), ("4", "JUMLAH_JAM")]),
    ("mtk 9d 123456789 2 jp", [("mtk", "MAPEL"), ("9d", "KELAS"), ("123456789", "NIP"), ("2", "JUMLAH_JAM")]),
    ("b sunda 7-b 198604122010012008 2 jam", [("b sunda", "MAPEL"), ("7-b", "KELAS"), ("198604122010012008", "NIP"), ("2", "JUMLAH_JAM")]),
    ("tik 8-d pak anton 123456789012345678 2jp", [("tik", "MAPEL"), ("8-d", "KELAS"), ("pak anton", "GURU"), ("123456789012345678", "NIP"), ("2", "JUMLAH_JAM")]),
    ("sbk 9a bu nina 198203032008012004 3 jam", [("sbk", "MAPEL"), ("9a", "KELAS"), ("bu nina", "GURU"), ("198203032008012004", "NIP"), ("3", "JUMLAH_JAM")]),
    ("olahraga 7e pak yanto 198002022005011003 3jp", [("olahraga", "MAPEL"), ("7e", "KELAS"), ("pak yanto", "GURU"), ("198002022005011003", "NIP"), ("3", "JUMLAH_JAM")]),
    ("pkn 8c pak deni 197501012000031005 3 jam", [("pkn", "MAPEL"), ("8c", "KELAS"), ("pak deni", "GURU"), ("197501012000031005", "NIP"), ("3", "JUMLAH_JAM")]),
    ("b indo 9-b bu sari 198804042010012006 6jp", [("b indo", "MAPEL"), ("9-b", "KELAS"), ("bu sari", "GURU"), ("198804042010012006", "NIP"), ("6", "JUMLAH_JAM")]),
    ("inggris 7-c bu rina 199001012015042001 4 jam", [("inggris", "MAPEL"), ("7-c", "KELAS"), ("bu rina", "GURU"), ("199001012015042001", "NIP"), ("4", "JUMLAH_JAM")]),
    ("sains 8e bu rini 198408082008042010 5jp", [("sains", "MAPEL"), ("8e", "KELAS"), ("bu rini", "GURU"), ("198408082008042010", "NIP"), ("5", "JUMLAH_JAM")]),
    ("sosial 9-d pak agus 197909092003121011 4 jam", [("sosial", "MAPEL"), ("9-d", "KELAS"), ("pak agus", "GURU"), ("197909092003121011", "NIP"), ("4", "JUMLAH_JAM")]),
    ("agama 7-a pak maman 196504121990011001 3jp", [("agama", "MAPEL"), ("7-a", "KELAS"), ("pak maman", "GURU"), ("196504121990011001", "NIP"), ("3", "JUMLAH_JAM")]),
    ("komputer 8-b bu lina 199206062015032008 2 jam", [("komputer", "MAPEL"), ("8-b", "KELAS"), ("bu lina", "GURU"), ("199206062015032008", "NIP"), ("2", "JUMLAH_JAM")]),
    ("plot ips buat 7b pak joko 197001011995031002 4jp", [("ips", "MAPEL"), ("7b", "KELAS"), ("pak joko", "GURU"), ("197001011995031002", "NIP"), ("4", "JUMLAH_JAM")]),
    ("masukin b.ing kls 9e buat bu desi 199501012020012001 4 jam", [("b.ing", "MAPEL"), ("9e", "KELAS"), ("bu desi", "GURU"), ("199501012020012001", "NIP"), ("4", "JUMLAH_JAM")]),
    ("jadwal mtk 8-c pak dodi 198505052009021007 5jp", [("mtk", "MAPEL"), ("8-c", "KELAS"), ("pak dodi", "GURU"), ("198505052009021007", "NIP"), ("5", "JUMLAH_JAM")]),
    ("tik 7d bu nina 198203032008012004 2 jam", [("tik", "MAPEL"), ("7d", "KELAS"), ("bu nina", "GURU"), ("198203032008012004", "NIP"), ("2", "JUMLAH_JAM")]),
    ("pjok 9-a pak yanto 198002022005011003 3jp", [("pjok", "MAPEL"), ("9-a", "KELAS"), ("pak yanto", "GURU"), ("198002022005011003", "NIP"), ("3", "JUMLAH_JAM")]),

    # --- KELOMPOK 3: STRUKTUR TERBALIK / KELAS DULUAN ---
    ("Untuk kelas 9A tolong isi dengan IPA 3 jam dari pak Anton 123456789", [("9A", "KELAS"), ("IPA", "MAPEL"), ("3", "JUMLAH_JAM"), ("pak Anton", "GURU"), ("123456789", "NIP")]),
    ("Di 8E masukin matematika 2 jp gurunya bu siti 198604122010012008", [("8E", "KELAS"), ("matematika", "MAPEL"), ("2", "JUMLAH_JAM"), ("bu siti", "GURU"), ("198604122010012008", "NIP")]),
    ("Kelas VII D mapel PAI 2 jam diisi oleh 123456789", [("VII D", "KELAS"), ("PAI", "MAPEL"), ("2", "JUMLAH_JAM"), ("123456789", "NIP")]),
    ("Bahasa inggris 4 jam di 9-C tolong diplot buat budi santoso 198705152011021003", [("Bahasa inggris", "MAPEL"), ("4", "JUMLAH_JAM"), ("9-C", "KELAS"), ("budi santoso", "GURU"), ("198705152011021003", "NIP")]),
    ("Seni musik kelas 7 B 3jp nipnya 199001012015042001", [("Seni musik", "MAPEL"), ("7 B", "KELAS"), ("3", "JUMLAH_JAM"), ("199001012015042001", "NIP")]),
    ("di kelas 8a tolong masukin mapel ips 4 jp gurunya pak dodi 198505052009021007", [("8a", "KELAS"), ("ips", "MAPEL"), ("4", "JUMLAH_JAM"), ("pak dodi", "GURU"), ("198505052009021007", "NIP")]),
    ("untuk vii c jadwalin b indo 6 jam dari bu sari 198804042010012006", [("vii c", "KELAS"), ("b indo", "MAPEL"), ("6", "JUMLAH_JAM"), ("bu sari", "GURU"), ("198804042010012006", "NIP")]),
    ("kelas 9d mapel pkn 3 jp gurunya bu lina 199206062015032008", [("9d", "KELAS"), ("pkn", "MAPEL"), ("3", "JUMLAH_JAM"), ("bu lina", "GURU"), ("199206062015032008", "NIP")]),
    ("di viii b tolong plot mtk 5 jam buat pak agus 197909092003121011", [("viii b", "KELAS"), ("mtk", "MAPEL"), ("5", "JUMLAH_JAM"), ("pak agus", "GURU"), ("197909092003121011", "NIP")]),
    ("kelas 7e b.sunda 2 jp dari pak maman 196504121990011001", [("7e", "KELAS"), ("b.sunda", "MAPEL"), ("2", "JUMLAH_JAM"), ("pak maman", "GURU"), ("196504121990011001", "NIP")]),
    ("buat ix a masukin tik 2 jam gurunya pak yanto 198002022005011003", [("ix a", "KELAS"), ("tik", "MAPEL"), ("2", "JUMLAH_JAM"), ("pak yanto", "GURU"), ("198002022005011003", "NIP")]),
    ("di 8c jadwalin pjok 3 jp dari pak deni 197501012000031005", [("8c", "KELAS"), ("pjok", "MAPEL"), ("3", "JUMLAH_JAM"), ("pak deni", "GURU"), ("197501012000031005", "NIP")]),
    ("kelas vii a mapel ipa 5 jam gurunya bu rini 198408082008042010", [("vii a", "KELAS"), ("ipa", "MAPEL"), ("5", "JUMLAH_JAM"), ("bu rini", "GURU"), ("198408082008042010", "NIP")]),
    ("untuk 9b tolong isi b inggris 4 jp dari bu nina 198203032008012004", [("9b", "KELAS"), ("b inggris", "MAPEL"), ("4", "JUMLAH_JAM"), ("bu nina", "GURU"), ("198203032008012004", "NIP")]),
    ("kelas 8d mapel ips 4 jam gurunya pak joko 197001011995031002", [("8d", "KELAS"), ("ips", "MAPEL"), ("4", "JUMLAH_JAM"), ("pak joko", "GURU"), ("197001011995031002", "NIP")]),
    ("di vii e jadwalin mtk 5 jp dari pak anton 198107072005011009", [("vii e", "KELAS"), ("mtk", "MAPEL"), ("5", "JUMLAH_JAM"), ("pak anton", "GURU"), ("198107072005011009", "NIP")]),
    ("kelas ix c mapel b indo 6 jam gurunya bu desi 199501012020012001", [("ix c", "KELAS"), ("b indo", "MAPEL"), ("6", "JUMLAH_JAM"), ("bu desi", "GURU"), ("199501012020012001", "NIP")]),
    ("buat 8e masukin pai 3 jp dari bu siti 198604122010012008", [("8e", "KELAS"), ("pai", "MAPEL"), ("3", "JUMLAH_JAM"), ("bu siti", "GURU"), ("198604122010012008", "NIP")]),
    ("di 7b tolong plot ipa 5 jam buat pak budi 198705152011021003", [("7b", "KELAS"), ("ipa", "MAPEL"), ("5", "JUMLAH_JAM"), ("pak budi", "GURU"), ("198705152011021003", "NIP")]),
    ("kelas 9a mapel seni musik 3 jp gurunya pak agus 197909092003121011", [("9a", "KELAS"), ("seni musik", "MAPEL"), ("3", "JUMLAH_JAM"), ("pak agus", "GURU"), ("197909092003121011", "NIP")]),

    # --- KELOMPOK 4: HANYA NIP ATAU HANYA NAMA ---
    ("jadwalin 123456789 ngajar ips di 8a 2 jam", [("123456789", "NIP"), ("ips", "MAPEL"), ("8a", "KELAS"), ("2", "JUMLAH_JAM")]),
    ("plot 198604122010012008 mtk 9b 2jp", [("198604122010012008", "NIP"), ("mtk", "MAPEL"), ("9b", "KELAS"), ("2", "JUMLAH_JAM")]),
    ("masukin 198705152011021003 b.indo vii e 3 jam", [("198705152011021003", "NIP"), ("b.indo", "MAPEL"), ("vii e", "KELAS"), ("3", "JUMLAH_JAM")]),
    ("ipa kls 8 c 123456789 4 jam", [("ipa", "MAPEL"), ("8 c", "KELAS"), ("123456789", "NIP"), ("4", "JUMLAH_JAM")]),
    ("7-d pjok 199001012015042001 2 jp", [("7-d", "KELAS"), ("pjok", "MAPEL"), ("199001012015042001", "NIP"), ("2", "JUMLAH_JAM")]),
    ("jadwal bu siti ngajar ipa di 7a 2 jam", [("bu siti", "GURU"), ("ipa", "MAPEL"), ("7a", "KELAS"), ("2", "JUMLAH_JAM")]),
    ("plot pak anton mtk 8b 3jp", [("pak anton", "GURU"), ("mtk", "MAPEL"), ("8b", "KELAS"), ("3", "JUMLAH_JAM")]),
    ("masukin bu rina b.inggris ix c 4 jam", [("bu rina", "GURU"), ("b.inggris", "MAPEL"), ("ix c", "KELAS"), ("4", "JUMLAH_JAM")]),
    ("ips kls 7 e pak joko 3 jam", [("ips", "MAPEL"), ("7 e", "KELAS"), ("pak joko", "GURU"), ("3", "JUMLAH_JAM")]),
    ("9-a pkn bu sari 2 jp", [("9-a", "KELAS"), ("pkn", "MAPEL"), ("bu sari", "GURU"), ("2", "JUMLAH_JAM")]),
    ("jadwalin 198203032008012004 ngajar seni budaya di 8d 3 jam", [("198203032008012004", "NIP"), ("seni budaya", "MAPEL"), ("8d", "KELAS"), ("3", "JUMLAH_JAM")]),
    ("plot 197501012000031005 pjok 7c 2jp", [("197501012000031005", "NIP"), ("pjok", "MAPEL"), ("7c", "KELAS"), ("2", "JUMLAH_JAM")]),
    ("masukin 198804042010012006 b sunda viii b 2 jam", [("198804042010012006", "NIP"), ("b sunda", "MAPEL"), ("viii b", "KELAS"), ("2", "JUMLAH_JAM")]),
    ("tik kls 9 e 199206062015032008 2 jam", [("tik", "MAPEL"), ("9 e", "KELAS"), ("199206062015032008", "NIP"), ("2", "JUMLAH_JAM")]),
    ("8-a agama 196504121990011001 3 jp", [("8-a", "KELAS"), ("agama", "MAPEL"), ("196504121990011001", "NIP"), ("3", "JUMLAH_JAM")]),
    ("jadwal pak budi ngajar mtk di 9b 4 jam", [("pak budi", "GURU"), ("mtk", "MAPEL"), ("9b", "KELAS"), ("4", "JUMLAH_JAM")]),
    ("plot bu rini ipa 7d 5jp", [("bu rini", "GURU"), ("ipa", "MAPEL"), ("7d", "KELAS"), ("5", "JUMLAH_JAM")]),
    ("masukin pak agus ips viii a 4 jam", [("pak agus", "GURU"), ("ips", "MAPEL"), ("viii a", "KELAS"), ("4", "JUMLAH_JAM")]),
    ("b indo kls 9 c bu desi 6 jam", [("b indo", "MAPEL"), ("9 c", "KELAS"), ("bu desi", "GURU"), ("6", "JUMLAH_JAM")]),
    ("7-b tik pak deni 2 jp", [("7-b", "KELAS"), ("tik", "MAPEL"), ("pak deni", "GURU"), ("2", "JUMLAH_JAM")]),

    # --- KELOMPOK 5: KELAS ROMAWI KECIL & TYPO ---
    ("tolong masukin bu rina 199001012015042001 b. inggris viii a 2 jam", [("bu rina", "GURU"), ("199001012015042001", "NIP"), ("b. inggris", "MAPEL"), ("viii a", "KELAS"), ("2", "JUMLAH_JAM")]),
    ("plot anton 123456789 ips ix d 2jp", [("anton", "GURU"), ("123456789", "NIP"), ("ips", "MAPEL"), ("ix d", "KELAS"), ("2", "JUMLAH_JAM")]),
    ("jadwal 198604122010012008 matematika vii c 3 jam", [("198604122010012008", "NIP"), ("matematika", "MAPEL"), ("vii c", "KELAS"), ("3", "JUMLAH_JAM")]),
    ("ipa viii-e 123456789 2 jp", [("ipa", "MAPEL"), ("viii-e", "KELAS"), ("123456789", "NIP"), ("2", "JUMLAH_JAM")]),
    ("pkn ix-b bu rina 199001012015042001 2jam", [("pkn", "MAPEL"), ("ix-b", "KELAS"), ("bu rina", "GURU"), ("199001012015042001", "NIP"), ("2", "JUMLAH_JAM")]),
    ("b indo vii-a pak dodi 198505052009021007 6jp", [("b indo", "MAPEL"), ("vii-a", "KELAS"), ("pak dodi", "GURU"), ("198505052009021007", "NIP"), ("6", "JUMLAH_JAM")]),
    ("mtk ix c 198107072005011009 5 jam", [("mtk", "MAPEL"), ("ix c", "KELAS"), ("198107072005011009", "NIP"), ("5", "JUMLAH_JAM")]),
    ("seni musik viii d bu lina 199206062015032008 3jp", [("seni musik", "MAPEL"), ("viii d", "KELAS"), ("bu lina", "GURU"), ("199206062015032008", "NIP"), ("3", "JUMLAH_JAM")]),
    ("pjok vii-b 197501012000031005 3 jam", [("pjok", "MAPEL"), ("vii-b", "KELAS"), ("197501012000031005", "NIP"), ("3", "JUMLAH_JAM")]),
    ("b sunda ix e bu sari 198804042010012006 2jp", [("b sunda", "MAPEL"), ("ix e", "KELAS"), ("bu sari", "GURU"), ("198804042010012006", "NIP"), ("2", "JUMLAH_JAM")]),
    ("ips viii c pak agus 197909092003121011 4 jam", [("ips", "MAPEL"), ("viii c", "KELAS"), ("pak agus", "GURU"), ("197909092003121011", "NIP"), ("4", "JUMLAH_JAM")]),
    ("agama vii-d 196504121990011001 3jp", [("agama", "MAPEL"), ("vii-d", "KELAS"), ("196504121990011001", "NIP"), ("3", "JUMLAH_JAM")]),
    ("tik ix a pak yanto 198002022005011003 2 jam", [("tik", "MAPEL"), ("ix a", "KELAS"), ("pak yanto", "GURU"), ("198002022005011003", "NIP"), ("2", "JUMLAH_JAM")]),
    ("ipa viii-b bu rini 198408082008042010 5jp", [("ipa", "MAPEL"), ("viii-b", "KELAS"), ("bu rini", "GURU"), ("198408082008042010", "NIP"), ("5", "JUMLAH_JAM")]),
    ("b inggris vii e 199501012020012001 4 jam", [("b inggris", "MAPEL"), ("vii e", "KELAS"), ("199501012020012001", "NIP"), ("4", "JUMLAH_JAM")]),
    ("pkn ix-d pak joko 197001011995031002 3jp", [("pkn", "MAPEL"), ("ix-d", "KELAS"), ("pak joko", "GURU"), ("197001011995031002", "NIP"), ("3", "JUMLAH_JAM")]),
    ("mtk viii-a bu nina 198203032008012004 5 jam", [("mtk", "MAPEL"), ("viii-a", "KELAS"), ("bu nina", "GURU"), ("198203032008012004", "NIP"), ("5", "JUMLAH_JAM")]),
    ("ips vii c 198705152011021003 4jp", [("ips", "MAPEL"), ("vii c", "KELAS"), ("198705152011021003", "NIP"), ("4", "JUMLAH_JAM")]),
    ("b indo ix-a bu siti 198604122010012008 6 jam", [("b indo", "MAPEL"), ("ix-a", "KELAS"), ("bu siti", "GURU"), ("198604122010012008", "NIP"), ("6", "JUMLAH_JAM")]),
    ("pjok viii-e pak anton 123456789012345678 3jp", [("pjok", "MAPEL"), ("viii-e", "KELAS"), ("pak anton", "GURU"), ("123456789012345678", "NIP"), ("3", "JUMLAH_JAM")])
]

TRAIN_DATA = [build_data(text, ents) for text, ents in RAW_DATA]

nlp = spacy.blank("id")
if "ner" not in nlp.pipe_names:
    ner = nlp.add_pipe("ner", last=True)
else:
    ner = nlp.get_pipe("ner")

for label in ["GURU", "NIP", "MAPEL", "KELAS", "JUMLAH_JAM"]:
    ner.add_label(label)

print("Memulai proses training model NLP spaCy...")
optimizer = nlp.begin_training()
other_pipes = [pipe for pipe in nlp.pipe_names if pipe != "ner"]
with nlp.disable_pipes(*other_pipes):
    epochs = 40
    for itn in range(epochs):
        random.shuffle(TRAIN_DATA)
        losses = {}
        for text, annotations in TRAIN_DATA:
            doc = nlp.make_doc(text)
            example = Example.from_dict(doc, annotations)
            nlp.update(
                [example], 
                drop=0.35, 
                sgd=optimizer, 
                losses=losses
            )
        
        if (itn + 1) % 5 == 0:
            print(f"Epoch {itn + 1:02d} | Loss: {losses.get('ner', 0):.4f}")

# Simpan Model
output_path = os.path.join(HERE, "model_nlp")
nlp.to_disk(output_path)
print(f"\n✅ Training selesai! Model berhasil disimpan di direktori: {output_path}")