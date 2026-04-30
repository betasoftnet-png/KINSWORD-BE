from django.urls import path
from .views import ChatHistoryView, DeleteChatView

urlpatterns = [
    path('history/', ChatHistoryView.as_view(), name='chat-history'),
    path('history/<str:conv_id>/', DeleteChatView.as_view(), name='delete-chat'),
]
