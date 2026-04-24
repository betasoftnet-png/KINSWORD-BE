from django.db import models

class Page(models.Model):
    url = models.URLField(unique=True)
    title = models.CharField(max_length=500, db_index=True)
    content = models.TextField()
    favicon = models.URLField(null=True, blank=True)
    word_count = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True, db_index=True)

    def __str__(self):
        return self.title or self.url

class Image(models.Model):
    page = models.ForeignKey(Page, on_delete=models.CASCADE, related_name="images")
    image_url = models.URLField()
    alt_text = models.CharField(max_length=300, blank=True)
    filename = models.CharField(max_length=300)
    local_image = models.ImageField(upload_to="crawled_images/", null=True, blank=True)
    favicon = models.URLField(null=True, blank=True)

    def __str__(self):
        return self.filename
