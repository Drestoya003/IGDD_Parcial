from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
import psycopg2
import os
from dotenv import load_dotenv

load_dotenv()

# Leer env
DB_HOST = os.getenv("DB_HOST")
DB_NAME = os.getenv("DB_NAME")
DB_USER = os.getenv("DB_USER")
DB_PASSWORD = os.getenv("DB_PASSWORD")
DB_PORT = os.getenv("DB_PORT")

# Conectar a PostgreSQL
conn = psycopg2.connect(
    host=DB_HOST,
    database=DB_NAME,
    user=DB_USER,
    password=DB_PASSWORD,
    port=DB_PORT
)
cursor = conn.cursor()

service = Service('/usr/bin/chromedriver')
driver = webdriver.Chrome(service=service)
driver.get('https://books.toscrape.com/index.html')

wait = WebDriverWait(driver, 10)

# Encontrar la info de los libros
elementPag = wait.until(EC.presence_of_element_located(
    (By.XPATH, '//*[@id="default"]/div/div/div/div/section/div[2]/div/ul/li[1]')
))
textPag = elementPag.text.strip()
lastPag = int(textPag.split("of")[-1].strip())
print("Total de páginas:", lastPag)
actualPage = 1

# Recorremos todas las páginas
while actualPage <= lastPag:
    print(f"\n=== Página {actualPage} ====================================================")

    books = wait.until(EC.presence_of_all_elements_located(
        (By.XPATH, '//*[@id="default"]/div/div/div/div/section/div[2]/ol/li/article/h3/a')
    ))

    for book in books:
        titulo = book.text
        enlace = book.get_attribute("href")

        driver.execute_script("window.open(arguments[0]);", enlace)
        driver.switch_to.window(driver.window_handles[1])

        # Rating y portada
        try:
            rating_element = driver.find_element(By.CSS_SELECTOR, "p.star-rating")
            rating_class = rating_element.get_attribute("class") 
            rating_word = rating_class.split()[-1]
            rating_map = {"Zero": 0, "One": 1, "Two": 2, "Three": 3, "Four": 4, "Five": 5}
            rating = rating_map.get(rating_word, None)

            portada_element = driver.find_element(By.XPATH, '//*[@id="product_gallery"]/div/div/div/img')
            portada_url = portada_element.get_attribute("src")
        except:
            rating = None
            portada_url = None

        # Descripción
        try:
            descripcion = driver.find_element(By.XPATH, '//*[@id="content_inner"]/article/p').text.strip()
        except:
            descripcion = "No disponible"

        # Detalles del libro 
        detalles = {}
        try:
            filas = driver.find_elements(By.CSS_SELECTOR, "table.table.table-striped tr")
            for fila in filas:
                clave = fila.find_element(By.TAG_NAME, "th").text.strip()
                valor = fila.find_element(By.TAG_NAME, "td").text.strip()
                detalles[clave] = valor
        except:
            detalles = {}

        # Categoría
        try:
            categoria = driver.find_element(By.XPATH, '//*[@id="default"]/div/div/ul/li[3]/a').text.strip()
        except:
            categoria = "Desconocido"

    
        cursor.execute("SELECT category_id FROM Category WHERE category = %s", (categoria,))
        cat_row = cursor.fetchone()
        if cat_row:
            category_id = cat_row[0]
        else:
            cursor.execute("INSERT INTO Category (category) VALUES (%s) RETURNING category_id", (categoria,))
            category_id = cursor.fetchone()[0]
            conn.commit()

        #Books
        upc = detalles.get("UPC", None)
        stock_str = detalles.get("Availability", "0")
        stock = int(''.join([c for c in stock_str if c.isdigit()])) if stock_str else 0

        cursor.execute("""
            INSERT INTO Books (upc, titulo, rating, link_portada, category_id, stock, descripcion)
            VALUES (%s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (upc) DO NOTHING
        """, (upc, titulo, rating, portada_url, category_id, stock, descripcion))
        conn.commit()

        #Precios
        if "Price (excl. tax)" in detalles:
            cursor.execute("""
                INSERT INTO Price (book_upc, value, type)
                VALUES (%s, %s, %s)
            """, (upc, float(detalles["Price (excl. tax)"].replace("£", "").strip()), "NoTax"))

        if "Price (incl. tax)" in detalles:
            cursor.execute("""
                INSERT INTO Price (book_upc, value, type)
                VALUES (%s, %s, %s)
            """, (upc, float(detalles["Price (incl. tax)"].replace("£", "").strip()), "Tax"))

        conn.commit()

        print(titulo)

        # Cerrar pestaña
        driver.close()
        driver.switch_to.window(driver.window_handles[0])

    actualPage += 1
    try:
        next_button = wait.until(EC.element_to_be_clickable((By.CSS_SELECTOR, 'li.next a')))
        next_button.click()
    except:
        print("No se encontró el botón de siguiente página.")
        break

driver.quit()
cursor.close()
conn.close()
