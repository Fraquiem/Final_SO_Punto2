import os
from fastapi import FastAPI, File, UploadFile, Form, HTTPException, status
import boto3
from botocore.exceptions import ClientError
from dotenv import load_dotenv

# Cargar variables de entorno del archivo .env
load_dotenv()

app = FastAPI(
    title="FastAPI S3 Storage Service",
    description="API para cargar y recuperar imágenes organizadas por usuario en AWS S3",
    version="1.0.0"
)

BUCKET_NAME = os.getenv("AWS_BUCKET_NAME")
REGION = os.getenv("AWS_REGION", "us-east-1")

# Inicializar el cliente S3 (boto3 detecta automáticamente tu AWS CLI)
s3_client = boto3.client("s3", region_name=REGION)

# Restricciones de formatos permitidos
ALLOWED_EXTENSIONS = {".png", ".jpg", ".jpeg"}
ALLOWED_CONTENT_TYPES = {"image/png", "image/jpeg"}


@app.post("/upload", status_code=status.HTTP_201_CREATED)
async def upload_image(
    username: str = Form(..., description="Nombre del usuario dueño de la imagen"),
    file: UploadFile = File(..., description="Archivo de imagen (PNG, JPG, JPEG)")
):
    """
    Punto de acceso POST para cargar una imagen a S3 organizada dentro
    de una 'carpeta' con el nombre del usuario.
    """
    # 1. Validar la extensión del archivo y su Content-Type
    file_ext = os.path.splitext(file.filename)[1].lower()
    if file_ext not in ALLOWED_EXTENSIONS or file.content_type not in ALLOWED_CONTENT_TYPES:
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail=f"Formato inválido ('{file.content_type}'). Solo se aceptan imágenes PNG, JPG o JPEG."
        )
    
    # 2. Definir la estructura de almacenamiento en S3: usuario/nombre_archivo
    s3_key = f"{username.strip()}/{file.filename}"
    
    try:
        # 3. Subir el archivo directamente desde la memoria (stream) a S3
        s3_client.upload_fileobj(
            file.file,
            BUCKET_NAME,
            s3_key,
            ExtraArgs={"ContentType": file.content_type}
        )
        
        return {
            "status": "success",
            "message": f"Imagen guardada exitosamente en S3 bajo el usuario '{username}'",
            "stored_path": s3_key
        }
        
    except ClientError as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Error interno al interactuar con S3: {e.response['Error']['Message']}"
        )


@app.get("/image", status_code=status.HTTP_200_OK)
async def get_image(username: str, filename: str):
    """
    Punto de acceso GET para verificar la existencia de un archivo en S3,
    extraer su fecha de creación y retornar una URL prefirmada de acceso temporal.
    """
    s3_key = f"{username.strip()}/{filename.strip()}"
    
    try:
        # 1. Verificar existencia del objeto y recuperar metadatos reales de S3
        metadata = s3_client.head_object(Bucket=BUCKET_NAME, Key=s3_key)
        storage_date = metadata.get("LastModified")
        
        # 2. Generar una URL prefirmada (válida por 1 hora = 3600 segundos)
        presigned_url = s3_client.generate_presigned_url(
            'get_object',
            Params={'Bucket': BUCKET_NAME, 'Key': s3_key},
            ExpiresIn=3600
        )
        
        return {
            "username": username,
            "filename": filename,
            "storage_date": storage_date.isoformat() if storage_date else None,
            "presigned_url": presigned_url
        }
        
    except ClientError as e:
        # Si S3 devuelve un error 404, significa que la ruta completa (usuario/imagen) no existe
        if e.response['Error']['Code'] == '404':
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"No se encontró el registro para el usuario '{username}' con la imagen '{filename}' en el servidor de S3."
            )
        
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Error al conectar con S3: {e.response['Error']['Message']}"
        )