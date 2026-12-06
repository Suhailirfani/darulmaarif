from django import forms
from .models import Registration

class RegistrationForm(forms.ModelForm):
    pin_code = forms.CharField(required=True, label="PIN Code")
    paid_amount = forms.IntegerField(
        required=False,
        min_value=0,
        label="Paid Amount (₹)",
        widget=forms.NumberInput(attrs={
            'min': '0',
            'step': '1',
            'placeholder': 'Enter paid amount (e.g. 500) or leave blank / 0 if not paid yet'
        })
    )

    class Meta:
        model = Registration
        fields = [
            'name', 'house_name', 'place', 'post', 'pin_code', 'district',
            'mobile', 'whatsapp', 'paid_amount', 'transaction_time_and_date',
            'transaction_id', 'screenshot'
        ]
        widgets = {
            'transaction_time_and_date': forms.DateTimeInput(attrs={'type': 'datetime-local'}),
            'screenshot': forms.ClearableFileInput(attrs={'accept': 'image/*'}),
        }

    def __init__(self, *args, course=None, **kwargs):
        self.course = course
        super().__init__(*args, **kwargs)

    def clean_mobile(self):
        mobile = self.cleaned_data.get('mobile')
        if mobile:
            qs = Registration.objects.filter(mobile=mobile)
            if self.course:
                qs = qs.filter(course=self.course)
            elif self.instance and self.instance.course_id:
                qs = qs.filter(course=self.instance.course)
            if self.instance and self.instance.pk:
                qs = qs.exclude(pk=self.instance.pk)
            if qs.exists():
                raise forms.ValidationError("ഈ ഫോൺ നമ്പർ ഇതിനകം ഈ കോഴ്സിന് രജിസ്റ്റർ ചെയ്തതാണ്. (This phone number is already registered for this course.)")
        return mobile

    def clean(self):
        cleaned_data = super().clean()
        paid_amount = cleaned_data.get('paid_amount')
        screenshot = cleaned_data.get('screenshot')

        if paid_amount is not None and paid_amount > 0 and not screenshot:
            self.add_error('screenshot', 'Screenshot is required when Paid Amount is entered.')
        
        return cleaned_data

class PaymentCompletionForm(forms.Form):
    paid_amount = forms.IntegerField(
        min_value=1,
        required=False,
        label="Paid Amount (₹)",
        widget=forms.NumberInput(attrs={
            'min': '1',
            'step': '1',
            'placeholder': 'Enter paid amount (e.g. 500)'
        })
    )
    transaction_time_and_date = forms.DateTimeField(
        widget=forms.DateTimeInput(attrs={'type': 'datetime-local'}),
        required=True,
        label="Transaction Time and Date"
    )
    transaction_id = forms.CharField(max_length=100, required=False, label="Transaction ID")
    screenshot = forms.ImageField(
        widget=forms.ClearableFileInput(attrs={'accept': 'image/*'}),
        required=True,
        label="Screenshot"
    )
