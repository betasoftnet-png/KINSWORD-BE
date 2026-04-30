from django.db import models

class Conversation(models.Model):
    user_email = models.EmailField(db_index=True)
    conversation_id = models.CharField(max_length=255) # This will be the JS generated ID
    title = models.CharField(max_length=255, default="New Conversation")
    messages = models.JSONField(default=list)
    timestamp = models.BigIntegerField() # JS Date.now()
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = ('user_email', 'conversation_id')

    def __str__(self):
        return f"{self.user_email} - {self.title}"
